"""
Tests for the create_order Lambda (guardrail 4: no lost or duplicate orders), against a fake
DynamoDB (moto) and a recording EventBridge client. Nothing here touches the real AWS account.
"""
import datetime
import json
import os
import pathlib
import sys

import boto3
import pytest
from jsonschema import Draft202012Validator, FormatChecker
from moto import mock_aws

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "aws" / "lambda" / "create_order" / "src"))

import contract  # noqa: E402
import handler  # noqa: E402

TABLE = "orders"
BUS = "orders"
TODAY = datetime.date(2026, 12, 4)
CONTRACTS = ROOT / "contracts"


def schema(name):
    return Draft202012Validator(json.loads((CONTRACTS / f"{name}.schema.json").read_text(encoding="utf-8")),
                                format_checker=FormatChecker())


class RecordingEvents:
    """Stands in for the EventBridge client and keeps what was published."""

    def __init__(self, fail=False):
        self.entries, self.fail = [], fail

    def put_events(self, Entries):
        if self.fail:
            return {"FailedEntryCount": 1, "Entries": [{"ErrorCode": "InternalFailure"}]}
        self.entries.extend(Entries)
        return {"FailedEntryCount": 0, "Entries": [{"EventId": "1"}]}

    def answers(self):
        return [json.loads(e["Detail"]) for e in self.entries]


@pytest.fixture
def dynamodb(monkeypatch):
    monkeypatch.setenv("TABLE_NAME", TABLE)
    monkeypatch.setenv("EVENT_BUS_NAME", BUS)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    for key in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(key, "testing")
    with mock_aws():
        client = boto3.client("dynamodb", region_name="us-east-1")
        client.create_table(TableName=TABLE, BillingMode="PAY_PER_REQUEST",
                            AttributeDefinitions=[{"AttributeName": "pk", "AttributeType": "S"}],
                            KeySchema=[{"AttributeName": "pk", "KeyType": "HASH"}])
        yield client


def valid_payload(**changes):
    payload = json.loads((CONTRACTS / "examples" / "valid" / "opportunity-won.json").read_text(encoding="utf-8"))
    payload.update(changes)
    return payload


def sqs_event(*payloads, raw=None):
    records = []
    for i, payload in enumerate(payloads):
        body = json.dumps({"detail-type": "Opportunity_Won__e", "source": "aws.partner/salesforce.com/x",
                           "detail": {"payload": payload, "schemaId": "abc"}})
        records.append({"messageId": f"m{i}", "body": body})
    if raw is not None:
        records.append({"messageId": "raw", "body": raw})
    return {"Records": records}


def run(dynamodb, events, *payloads, raw=None):
    return handler.lambda_handler(sqs_event(*payloads, raw=raw), None, dynamodb=dynamodb,
                                  events=events, today=TODAY)


def orders(dynamodb):
    items = dynamodb.scan(TableName=TABLE)["Items"]
    return {i["pk"]["S"]: i["order_number"]["S"] for i in items if i["pk"]["S"].startswith("OPP#")}


# --- the contract, implemented twice, must agree ------------------------------------------

@pytest.mark.parametrize("path", sorted((CONTRACTS / "examples").glob("*/opportunity-won*.json")),
                         ids=lambda p: f"{p.parent.name}/{p.stem}")
def test_lambda_validation_agrees_with_the_json_schema(path):
    payload = json.loads(path.read_text(encoding="utf-8"))
    schema_ok = not list(schema("opportunity-won").iter_errors(payload))
    assert (contract.problems(payload) == []) is schema_ok


@pytest.mark.parametrize("change", [
    {"Amount__c": 0}, {"Amount__c": -5}, {"Amount__c": True}, {"Currency__c": "brl"},
    {"Close_Date__c": "2026-02-30"}, {"Close_Date__c": "04/12/2026"}, {"Schema_Version__c": 2},
    {"Account_Name__c": ""}, {"Account_Name__c": "x" * 256}, {"Opportunity_Id__c": "006short"},
])
def test_lambda_validation_agrees_on_edge_cases(change):
    payload = valid_payload(**change)
    assert bool(contract.problems(payload)) == bool(list(schema("opportunity-won").iter_errors(payload)))


def test_extra_salesforce_fields_are_accepted():
    """Event Relay adds CreatedDate and CreatedById to the payload."""
    assert contract.problems(valid_payload(CreatedDate="2026-12-04T15:00:00Z", CreatedById="005x")) == []


# --- orders --------------------------------------------------------------------------------

def test_a_won_opportunity_becomes_an_order_and_salesforce_gets_the_number(dynamodb):
    events = RecordingEvents()
    assert run(dynamodb, events, valid_payload()) == {"batchItemFailures": []}

    assert orders(dynamodb) == {"OPP#006Hs00001AbCdEIAV": "ORD-2026-000001"}
    [answer] = events.answers()
    assert answer == {"Opportunity_Id__c": "006Hs00001AbCdEIAV", "Order_Number__c": "ORD-2026-000001",
                      "Status__c": "Created", "Schema_Version__c": 1}
    assert not list(schema("order-created").iter_errors(answer)), "the answer follows the contract"
    assert events.entries[0]["Source"] == "csllabs.erp"
    assert events.entries[0]["DetailType"] == "OrderCreated"
    assert events.entries[0]["EventBusName"] == BUS


def test_the_same_event_twice_creates_one_order(dynamodb):
    events = RecordingEvents()
    run(dynamodb, events, valid_payload())
    run(dynamodb, events, valid_payload())

    assert len(orders(dynamodb)) == 1
    numbers = {a["Order_Number__c"] for a in events.answers()}
    assert numbers == {"ORD-2026-000001"}, "a repeat gets the same answer, never a second order"


def test_two_copies_in_one_batch_create_one_order(dynamodb):
    events = RecordingEvents()
    run(dynamodb, events, valid_payload(), valid_payload())
    assert len(orders(dynamodb)) == 1


def test_different_opportunities_get_sequential_numbers(dynamodb):
    events = RecordingEvents()
    run(dynamodb, events, valid_payload(), valid_payload(Opportunity_Id__c="006Hs00001AbCdEIAW"))
    assert sorted(orders(dynamodb).values()) == ["ORD-2026-000001", "ORD-2026-000002"]


def test_numbers_restart_each_year(dynamodb):
    events = RecordingEvents()
    handler.lambda_handler(sqs_event(valid_payload()), None, dynamodb=dynamodb, events=events,
                           today=datetime.date(2027, 1, 2))
    assert orders(dynamodb) == {"OPP#006Hs00001AbCdEIAV": "ORD-2027-000001"}


def test_an_invalid_event_is_rejected_with_the_reason_and_creates_nothing(dynamodb):
    events = RecordingEvents()
    payload = valid_payload()
    del payload["Amount__c"]
    assert run(dynamodb, events, payload) == {"batchItemFailures": []}

    assert orders(dynamodb) == {}
    [answer] = events.answers()
    assert answer["Status__c"] == "Rejected"
    assert "Amount" in answer["Message__c"]
    assert not list(schema("order-created").iter_errors(answer)), "a rejection also follows the contract"


def test_an_event_without_an_opportunity_goes_to_the_dead_letter_queue(dynamodb):
    """Nobody to answer: the message fails, is retried, and ends in the DLQ with an alarm."""
    events = RecordingEvents()
    result = run(dynamodb, events, valid_payload(Opportunity_Id__c=None))
    assert result == {"batchItemFailures": [{"itemIdentifier": "m0"}]}
    assert events.entries == []


def test_a_message_that_is_not_an_eventbridge_event_fails_alone(dynamodb):
    events = RecordingEvents()
    result = run(dynamodb, events, valid_payload(), raw="not json")
    assert result == {"batchItemFailures": [{"itemIdentifier": "raw"}]}
    assert len(orders(dynamodb)) == 1, "the good message in the same batch still went through"


def test_when_eventbridge_refuses_the_answer_the_message_is_retried(dynamodb):
    result = run(dynamodb, RecordingEvents(fail=True), valid_payload())
    assert result == {"batchItemFailures": [{"itemIdentifier": "m0"}]}

    events = RecordingEvents()
    run(dynamodb, events, valid_payload())  # the retry
    assert len(orders(dynamodb)) == 1
    assert [a["Order_Number__c"] for a in events.answers()] == ["ORD-2026-000001"]


def test_a_long_rejection_message_fits_salesforce():
    payload = {"Opportunity_Id__c": "006Hs00001AbCdEIAV"}
    answer = handler.process(json.dumps({"detail": {"payload": payload}}), None, TABLE, TODAY)
    assert answer["Status__c"] == "Rejected" and len(answer["Message__c"]) <= 255


def test_the_manual_test_events_match_the_handler():
    """aws/events/*.sample.json are what the consultant sends by hand in M3."""
    for path in (ROOT / "aws" / "events").glob("*.sample.json"):
        [entry] = json.loads(path.read_text(encoding="utf-8"))
        detail = json.loads(entry["Detail"])
        assert entry["DetailType"] == "Opportunity_Won__e"
        assert entry["EventBusName"] == "order-events-sandbox"
        handler.payload_of(json.dumps({"detail": detail}))
