"""
create_order: turns Opportunity_Won__e into an order in the "ERP" and answers Salesforce.

Trigger: SQS (the queue behind the EventBridge rule), batches of up to 10 messages, with
ReportBatchItemFailures: a message that fails goes back to the queue, and after 3 attempts to the
dead-letter queue, which raises an alarm (guardrail 4: nothing is lost).

For each message:
1. Read the EventBridge event in the message body; the Salesforce fields are in detail.payload.
2. Validate them against the contract. Invalid → answer Rejected with the reasons, create nothing.
3. Valid → reserve the next order number and write the order with a condition: one order per
   opportunity id. If the order already exists (the same event delivered twice), keep it.
4. Publish OrderCreated on the orders bus. On a repeat delivery the stored answer is published
   again: Salesforce may get the same answer twice (harmless), but never two different orders.

Order numbers come from an atomic counter per year (ORD-2026-000001...). A number reserved by an
attempt that then finds an existing order is skipped, so the sequence can have gaps.
"""
import datetime
import json
import logging
import os

import boto3
from botocore.exceptions import ClientError

from contract import problems

logger = logging.getLogger()
logger.setLevel(logging.INFO)

SOURCE = "csllabs.erp"
DETAIL_TYPE = "OrderCreated"
SCHEMA_VERSION = 1

_dynamodb = None
_events = None


def clients():
    global _dynamodb, _events
    if _dynamodb is None:
        _dynamodb = boto3.client("dynamodb")
        _events = boto3.client("events")
    return _dynamodb, _events


class Retry(Exception):
    """The message must be retried (sent back to the queue)."""


def lambda_handler(event, context, dynamodb=None, events=None, today=None):
    if dynamodb is None or events is None:
        dynamodb, events = clients()
    table = os.environ["TABLE_NAME"]
    bus = os.environ["EVENT_BUS_NAME"]
    failures = []
    for record in event.get("Records", []):
        message_id = record.get("messageId")
        try:
            answer = process(record.get("body"), dynamodb, table, today or datetime.date.today())
            publish(answer, events, bus)
        except Exception:  # every failure is retried; the log keeps the reason
            logger.exception("message %s failed and goes back to the queue", message_id)
            failures.append({"itemIdentifier": message_id})
    return {"batchItemFailures": failures}


def payload_of(body):
    try:
        envelope = json.loads(body)
    except (TypeError, ValueError):
        raise Retry("the message body is not JSON")
    detail = envelope.get("detail") if isinstance(envelope, dict) else None
    payload = detail.get("payload") if isinstance(detail, dict) else None
    if not isinstance(payload, dict):
        raise Retry("the EventBridge event has no detail.payload")
    return payload


def process(body, dynamodb, table, today):
    payload = payload_of(body)
    opportunity_id = payload.get("Opportunity_Id__c")
    found = problems(payload)
    if found:
        if not isinstance(opportunity_id, str) or not opportunity_id.startswith("006"):
            # Without an opportunity there is nobody to answer: let it reach the dead-letter queue.
            raise Retry("; ".join(found))
        logger.info("opportunity %s rejected: %s", opportunity_id, "; ".join(found))
        return {"Opportunity_Id__c": opportunity_id, "Status__c": "Rejected",
                "Message__c": ("; ".join(found))[:255], "Schema_Version__c": SCHEMA_VERSION}

    existing = get_order(dynamodb, table, opportunity_id)
    if existing:
        logger.info("opportunity %s already has order %s", opportunity_id, existing)
        return created(opportunity_id, existing)

    number = next_order_number(dynamodb, table, today.year)
    try:
        dynamodb.put_item(
            TableName=table,
            Item={
                "pk": {"S": f"OPP#{opportunity_id}"},
                "order_number": {"S": number},
                "account_name": {"S": payload["Account_Name__c"]},
                "amount": {"N": str(payload["Amount__c"])},
                "currency": {"S": payload["Currency__c"]},
                "close_date": {"S": payload["Close_Date__c"]},
                "created_at": {"S": datetime.datetime.now(datetime.timezone.utc).isoformat()},
            },
            ConditionExpression="attribute_not_exists(pk)",
        )
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
        number = get_order(dynamodb, table, opportunity_id)  # created meanwhile by another attempt
    logger.info("opportunity %s → order %s", opportunity_id, number)
    return created(opportunity_id, number)


def created(opportunity_id, number):
    return {"Opportunity_Id__c": opportunity_id, "Order_Number__c": number,
            "Status__c": "Created", "Schema_Version__c": SCHEMA_VERSION}


def get_order(dynamodb, table, opportunity_id):
    item = dynamodb.get_item(TableName=table, Key={"pk": {"S": f"OPP#{opportunity_id}"}},
                             ConsistentRead=True).get("Item")
    return item["order_number"]["S"] if item else None


def next_order_number(dynamodb, table, year):
    result = dynamodb.update_item(
        TableName=table,
        Key={"pk": {"S": f"COUNTER#{year}"}},
        UpdateExpression="ADD next_value :one",
        ExpressionAttributeValues={":one": {"N": "1"}},
        ReturnValues="UPDATED_NEW",
    )
    return f"ORD-{year}-{int(result['Attributes']['next_value']['N']):06d}"


def publish(answer, events, bus):
    result = events.put_events(Entries=[{
        "Source": SOURCE,
        "DetailType": DETAIL_TYPE,
        "Detail": json.dumps(answer),
        "EventBusName": bus,
    }])
    if result.get("FailedEntryCount", 0):
        raise Retry(f"EventBridge refused the answer: {result['Entries']}")
