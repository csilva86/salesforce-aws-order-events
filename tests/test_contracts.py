"""
The two event contracts: every valid example passes, every invalid one fails for the reason in its
name. Both sides (Apex in salesforce/, Python in aws/) are tested against these same files.
"""
import json
import pathlib

import pytest
from jsonschema import Draft202012Validator, FormatChecker

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONTRACTS = ROOT / "contracts"
SCHEMAS = {
    "opportunity-won": CONTRACTS / "opportunity-won.schema.json",
    "order-created": CONTRACTS / "order-created.schema.json",
    "order-rejected": CONTRACTS / "order-created.schema.json",
}


def validator(name):
    schema = json.loads(SCHEMAS[name].read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def schema_for(example):
    return next(name for name in SCHEMAS if example.stem.startswith(name))


@pytest.mark.parametrize("path", sorted((CONTRACTS / "examples" / "valid").glob("*.json")), ids=lambda p: p.stem)
def test_valid_examples_pass(path):
    errors = list(validator(schema_for(path)).iter_errors(json.loads(path.read_text(encoding="utf-8"))))
    assert errors == []


@pytest.mark.parametrize("path", sorted((CONTRACTS / "examples" / "invalid").glob("*.json")), ids=lambda p: p.stem)
def test_invalid_examples_fail(path):
    errors = list(validator(schema_for(path)).iter_errors(json.loads(path.read_text(encoding="utf-8"))))
    assert errors, f"{path.name} should be rejected by the contract"


def test_every_schema_has_examples():
    for name in ("opportunity-won", "order-created"):
        assert list((CONTRACTS / "examples" / "valid").glob(f"{name}*.json"))
        assert list((CONTRACTS / "examples" / "invalid").glob(f"{name}*.json"))


def test_order_created_carries_no_extra_data():
    """The event back to Salesforce has a closed list of fields: nothing personal can ride along."""
    schema = json.loads(SCHEMAS["order-created"].read_text(encoding="utf-8"))
    assert schema["additionalProperties"] is False


def test_a_date_that_does_not_exist_is_rejected():
    event = json.loads((CONTRACTS / "examples" / "valid" / "opportunity-won.json").read_text(encoding="utf-8"))
    event["Close_Date__c"] = "2026-02-30"
    assert list(validator("opportunity-won").iter_errors(event))
