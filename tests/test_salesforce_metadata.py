"""
The Salesforce metadata matches the event contracts. Apex cannot read files from the repository,
so this test does the cross-check from the outside: the fields of Opportunity_Won__e are exactly
the properties of contracts/opportunity-won.schema.json, with compatible types and lengths.
"""
import json
import pathlib
import xml.etree.ElementTree as ET

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFAULT = ROOT / "salesforce" / "force-app" / "main" / "default"
NS = {"m": "http://soap.sforce.com/2006/04/metadata"}


def xml(path):
    return ET.parse(path).getroot()


def text(root, tag):
    node = root.find(f"m:{tag}", NS)
    return None if node is None else node.text


def event_fields(event):
    folder = DEFAULT / "objects" / event / "fields"
    return {p.name.split(".")[0]: xml(p) for p in folder.glob("*.field-meta.xml")}


def contract(name):
    return json.loads((ROOT / "contracts" / f"{name}.schema.json").read_text(encoding="utf-8"))


def test_opportunity_won_fields_are_the_contract_properties():
    assert set(event_fields("Opportunity_Won__e")) == set(contract("opportunity-won")["properties"])


@pytest.mark.parametrize("field, prop", [
    (f, p) for f, p in contract("opportunity-won")["properties"].items()
])
def test_opportunity_won_field_types_match(field, prop):
    meta = event_fields("Opportunity_Won__e")[field]
    sf_type = text(meta, "type")
    if prop.get("type") == "string" and prop.get("format") == "date":
        assert sf_type == "Date"
    elif prop.get("type") == "string":
        assert sf_type == "Text"
        length = int(text(meta, "length"))
        if "maxLength" in prop:
            assert length == prop["maxLength"], f"{field}: Salesforce length {length}, contract {prop['maxLength']}"
        if field == "Opportunity_Id__c":
            assert length == 18
        if field == "Currency__c":
            assert length == 3
    else:
        assert sf_type == "Number"
        if "const" in prop:
            assert text(meta, "scale") == "0"


def test_event_is_published_after_commit():
    """A save that rolls back must never reach AWS."""
    meta = xml(DEFAULT / "objects" / "Opportunity_Won__e" / "Opportunity_Won__e.object-meta.xml")
    assert text(meta, "publishBehavior") == "PublishAfterCommit"
    assert text(meta, "eventType") == "HighVolume"


def test_event_is_on_the_order_channel():
    member = xml(DEFAULT / "platformEventChannelMembers"
                 / "Order_Events_chn_Opportunity_Won_e.platformEventChannelMember-meta.xml")
    assert text(member, "eventChannel") == "Order_Events__chn"
    assert text(member, "selectedEntity") == "Opportunity_Won__e"
    assert (DEFAULT / "platformEventChannels" / "Order_Events__chn.platformEventChannel-meta.xml").exists()


def test_erp_status_values_match_the_contract():
    meta = xml(DEFAULT / "objects" / "Opportunity" / "fields" / "ERP_Order_Status__c.field-meta.xml")
    values = {v.find("m:fullName", NS).text for v in meta.iter(f"{{{NS['m']}}}value")}
    answers = set(contract("order-created")["properties"]["Status__c"]["enum"])
    assert values == answers | {"Pending"}


def test_erp_order_number_fits_the_contract_pattern():
    meta = xml(DEFAULT / "objects" / "Opportunity" / "fields" / "ERP_Order_Number__c.field-meta.xml")
    assert int(text(meta, "length")) >= len("ORD-2026-000123")


def test_sales_users_can_only_read_the_erp_fields():
    """Least privilege: only the integration writes the ERP fields."""
    meta = xml(DEFAULT / "permissionsets" / "ERP_Order_Fields_Read.permissionset-meta.xml")
    perms = meta.findall("m:fieldPermissions", NS)
    assert {text(p, "field") for p in perms} == {
        "Opportunity.ERP_Order_Number__c", "Opportunity.ERP_Order_Status__c", "Opportunity.ERP_Order_Message__c"}
    assert all(text(p, "editable") == "false" and text(p, "readable") == "true" for p in perms)


def test_apex_code_uses_the_contract_version():
    source = (DEFAULT / "classes" / "OpportunityWonPublisher.cls").read_text(encoding="utf-8")
    version = contract("opportunity-won")["properties"]["Schema_Version__c"]["const"]
    assert f"SCHEMA_VERSION = {version};" in source


def test_every_apex_class_has_a_test():
    classes = {p.stem for p in (DEFAULT / "classes").glob("*.cls")}
    for name in classes - {c for c in classes if c.endswith("Test")}:
        assert f"{name}Test" in classes, f"{name} has no test class"


# --- M4: the way back --------------------------------------------------------------------------

def test_order_created_fields_are_the_contract_properties():
    assert set(event_fields("Order_Created__e")) == set(contract("order-created")["properties"])


@pytest.mark.parametrize("field, minimum", [
    ("Opportunity_Id__c", 18), ("Order_Number__c", len("ORD-2026-000123")),
    ("Status__c", max(len(v) for v in ["Created", "Rejected"])), ("Message__c", 255),
])
def test_order_created_text_fields_fit_the_contract(field, minimum):
    meta = event_fields("Order_Created__e")[field]
    assert text(meta, "type") == "Text"
    assert int(text(meta, "length")) >= minimum
    max_length = contract("order-created")["properties"][field].get("maxLength")
    if max_length:
        assert int(text(meta, "length")) == max_length


def test_the_rejection_reason_fits_on_the_opportunity():
    meta = xml(DEFAULT / "objects" / "Opportunity" / "fields" / "ERP_Order_Message__c.field-meta.xml")
    assert int(text(meta, "length")) >= contract("order-created")["properties"]["Message__c"]["maxLength"]


def test_integration_user_can_only_publish_the_answer():
    """Least privilege for the user behind the External Client App."""
    meta = xml(DEFAULT / "permissionsets" / "Order_Events_Integration.permissionset-meta.xml")
    [perm] = meta.findall("m:objectPermissions", NS)
    assert text(perm, "object") == "Order_Created__e"
    assert text(perm, "allowCreate") == "true" and text(perm, "allowRead") == "true"
    for flag in ("allowEdit", "allowDelete", "modifyAllRecords", "viewAllRecords"):
        assert text(perm, flag) == "false"
    assert meta.findall("m:fieldPermissions", NS) == []
    assert meta.findall("m:userPermissions", NS) == []


def test_the_answer_trigger_listens_to_order_created():
    source = (DEFAULT / "triggers" / "OrderCreatedTrigger.trigger").read_text(encoding="utf-8")
    assert "on Order_Created__e (after insert)" in source
