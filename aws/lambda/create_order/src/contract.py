"""
Validation of Opportunity_Won__e, mirroring contracts/opportunity-won.schema.json.

The Lambda has no third-party dependencies (nothing to package or patch), so the rules are written
here by hand. tests/test_create_order.py runs every example in contracts/examples/ through this
function and through the JSON Schema: both must agree, so this file cannot drift from the contract.
"""
import datetime
import re

OPPORTUNITY_ID = re.compile(r"^006[A-Za-z0-9]{15}$")
CURRENCY = re.compile(r"^[A-Z]{3}$")
SCHEMA_VERSION = 1


def problems(payload):
    """Return the list of contract violations (empty when the event is valid)."""
    if not isinstance(payload, dict):
        return ["the event payload is not an object"]
    found = []

    opp = payload.get("Opportunity_Id__c")
    if not isinstance(opp, str) or not OPPORTUNITY_ID.match(opp):
        found.append("Opportunity_Id__c is missing or is not an 18-character Opportunity Id")

    name = payload.get("Account_Name__c")
    if not isinstance(name, str) or not 1 <= len(name) <= 255:
        found.append("Account name is missing")

    amount = payload.get("Amount__c")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or amount <= 0:
        found.append("Amount is missing or not positive")

    currency = payload.get("Currency__c")
    if not isinstance(currency, str) or not CURRENCY.match(currency):
        found.append("Currency is missing or is not an ISO 4217 code")

    close = payload.get("Close_Date__c")
    try:
        if not isinstance(close, str) or len(close) != 10:
            raise ValueError
        datetime.date.fromisoformat(close)
    except ValueError:
        found.append("Close date is missing or is not a valid date (YYYY-MM-DD)")

    version = payload.get("Schema_Version__c")
    if isinstance(version, bool) or version != SCHEMA_VERSION:
        found.append(f"Schema_Version__c must be {SCHEMA_VERSION}")

    return found
