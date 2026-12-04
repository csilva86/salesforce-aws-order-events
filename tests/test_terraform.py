"""
Guardrails checked on the Terraform code itself, before anything reaches AWS
(the real `terraform validate` and `plan` run in CI from M5 and on the consultant's machine).
"""
import pathlib

import hcl2
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TF = ROOT / "aws" / "terraform"
FOLDERS = [TF, TF / "bootstrap"]

# Guardrail 1: only resource types without an hourly price. Adding one here is a conscious decision.
ALLOWED_RESOURCES = {
    "aws_s3_bucket", "aws_s3_bucket_versioning", "aws_s3_bucket_server_side_encryption_configuration",
    "aws_s3_bucket_public_access_block", "aws_s3_bucket_lifecycle_configuration", "aws_s3_bucket_policy",
    "aws_cloudwatch_event_bus", "aws_cloudwatch_event_rule", "aws_cloudwatch_event_target",
    "aws_sqs_queue", "aws_sqs_queue_policy", "aws_dynamodb_table", "aws_cloudwatch_log_group",
    "aws_iam_role", "aws_iam_role_policy", "aws_lambda_function", "aws_lambda_event_source_mapping",
    "aws_sns_topic", "aws_sns_topic_subscription", "aws_cloudwatch_metric_alarm",
    "aws_cloudwatch_event_connection", "aws_cloudwatch_event_api_destination",
    "aws_iam_openid_connect_provider",
}

READ_VERBS = ("Describe", "Get", "List")
TRUST_ACTIONS = {"sts:AssumeRole", "sts:AssumeRoleWithWebIdentity"}


def is_read(action):
    return action.split(":", 1)[1].startswith(READ_VERBS)


def policy_docs(folder):
    return [(n, b) for t, n, b in load(folder)["data"] if t == "aws_iam_policy_document"]


def clean(value):
    """python-hcl2 keeps the quotes of string literals: drop them."""
    if isinstance(value, str):
        return value[1:-1] if len(value) >= 2 and value[0] == value[-1] == '"' else value
    if isinstance(value, list):
        return [clean(v) for v in value]
    if isinstance(value, dict):
        return {clean(k): clean(v) for k, v in value.items() if k != "__is_block__"}
    return value


def load(folder):
    blocks = {"resource": [], "data": [], "provider": []}
    for path in sorted(folder.glob("*.tf")):
        parsed = clean(hcl2.load(path.open(encoding="utf-8")))
        for kind in blocks:
            for block in parsed.get(kind, []):
                for type_, named in block.items():
                    if kind == "provider":
                        blocks[kind].append((type_, None, named))
                    else:
                        for name, body in named.items():
                            blocks[kind].append((type_, name, body))
    return blocks


def resources(folder, type_=None):
    return [(t, n, b) for t, n, b in load(folder)["resource"] if type_ in (None, t)]


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_only_resources_without_an_hourly_price(folder):
    used = {t for t, _, _ in resources(folder)}
    assert used <= ALLOWED_RESOURCES, f"new resource types need a cost review: {used - ALLOWED_RESOURCES}"


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_every_resource_is_tagged_by_the_provider(folder):
    [(_, _, aws)] = [p for p in load(folder)["provider"] if p[0] == "aws"]
    tags = aws["default_tags"][0]["tags"]
    assert {"Project", "ManagedBy", "Repository"} <= set(tags)


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_allow_statements_are_narrow(folder):
    """Guardrail 2: either the actions or the resources are narrow, never neither.
    - "*" as a resource only for read actions (Describe/Get/List), or with a condition;
    - a wildcard action ("sqs:*") only on resources named one by one."""
    for name, body in policy_docs(folder):
        for statement in body.get("statement", []):
            actions = statement.get("actions", [])
            if statement.get("effect", "Allow") == "Deny" or set(actions) <= TRUST_ACTIONS:
                continue
            resources = statement.get("resources")
            assert resources, f"{name}: Allow without resources"
            if "*" in resources:
                assert all(is_read(a) for a in actions) or statement.get("condition"), \
                    f"{name}/{statement.get('sid')}: write action on every resource"
            if any(a == "*" or a.endswith(":*") for a in actions):
                assert "*" not in resources, f"{name}/{statement.get('sid')}: wildcard action on every resource"
                assert all("${" in r for r in resources), f"{name}/{statement.get('sid')}: name the resources"


@pytest.mark.parametrize("folder", FOLDERS, ids=lambda f: f.name)
def test_no_role_can_read_a_secret_value(folder):
    """Guardrail 3: not the Lambda, not EventBridge, not the pipeline."""
    for name, body in policy_docs(folder):
        for statement in body.get("statement", []):
            for action in statement.get("actions", []):
                assert action.lower() not in ("secretsmanager:getsecretvalue", "secretsmanager:*",
                                              "ssm:getparameter", "ssm:getparameters", "kms:decrypt"), \
                    f"{name}: {action}"


def test_pipeline_roles_trust_only_this_repository():
    docs = dict(policy_docs(TF / "bootstrap"))
    expected = {
        "trust_plan": "repo:${var.github_repository}:pull_request",
        "trust_apply": "repo:${var.github_repository}:environment:production",
    }
    for doc, subject in expected.items():
        [statement] = docs[doc]["statement"]
        assert statement["actions"] == ["sts:AssumeRoleWithWebIdentity"]
        conditions = {c["variable"]: c for c in statement["condition"]}
        assert conditions["${local.oidc}:sub"]["test"] == "StringEquals"
        assert conditions["${local.oidc}:sub"]["values"] == [subject]
        assert conditions["${local.oidc}:aud"]["values"] == ["sts.amazonaws.com"]


def test_the_plan_role_cannot_change_anything():
    docs = dict(policy_docs(TF / "bootstrap"))
    actions = [a for s in docs["read_for_plan"]["statement"] for a in s["actions"]]
    assert all(is_read(a) for a in actions), [a for a in actions if not is_read(a)]
    attached = {b["policy"] for _, n, b in resources(TF / "bootstrap", "aws_iam_role_policy") if "plan" in b["role"]}
    assert attached == {"${data.aws_iam_policy_document.read_for_plan.json}"}


def test_the_apply_role_can_pass_roles_only_to_their_service():
    docs = dict(policy_docs(TF / "bootstrap"))
    [passrole] = [s for s in docs["manage_project"]["statement"] if s["actions"] == ["iam:PassRole"]]
    [condition] = passrole["condition"]
    assert condition["variable"] == "iam:PassedToService"
    assert set(condition["values"]) == {"lambda.amazonaws.com", "events.amazonaws.com"}
    iam_actions = {a for s in docs["manage_project"]["statement"] for a in s["actions"] if a.startswith("iam:")}
    assert not {"iam:AttachRolePolicy", "iam:CreateUser", "iam:CreateAccessKey", "iam:*"} & iam_actions


def test_lambda_permissions_are_exactly_its_job():
    [(_, _, doc)] = [d for d in load(TF)["data"] if d[0] == "aws_iam_policy_document" and d[1] == "create_order"]
    actions = sorted(a for s in doc["statement"] for a in s["actions"])
    assert actions == sorted([
        "logs:CreateLogStream", "logs:PutLogEvents",
        "sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes", "sqs:ChangeMessageVisibility",
        "dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem",
        "events:PutEvents",
    ])


def test_queues_are_encrypted_and_failures_end_in_the_dlq():
    queues = {n: b for _, n, b in resources(TF, "aws_sqs_queue")}
    assert all(q["sqs_managed_sse_enabled"] for q in queues.values())
    assert "create_order_dlq" in queues["create_order"]["redrive_policy"]
    assert "maxReceiveCount     = 3" in queues["create_order"]["redrive_policy"] or \
        "maxReceiveCount = 3" in queues["create_order"]["redrive_policy"].replace("  ", " ")
    visibility = queues["create_order"]["visibility_timeout_seconds"]
    [(_, _, function)] = resources(TF, "aws_lambda_function")
    assert visibility >= 6 * function["timeout"], "AWS recommends visibility ≥ 6 × the Lambda timeout"


def test_event_targets_keep_undeliverable_events():
    for _, name, target in resources(TF, "aws_cloudwatch_event_target"):
        assert target.get("dead_letter_config"), f"{name}: no dead-letter queue"


def test_lambda_reports_partial_batch_failures_and_cannot_fan_out():
    [(_, _, mapping)] = resources(TF, "aws_lambda_event_source_mapping")
    assert mapping["function_response_types"] == ["ReportBatchItemFailures"]
    assert mapping["scaling_config"][0]["maximum_concurrency"] <= 5


def test_logs_expire():
    for _, name, group in resources(TF, "aws_cloudwatch_log_group"):
        assert group.get("retention_in_days"), f"{name}: logs kept forever cost forever"


def test_table_is_on_demand():
    for _, name, table in resources(TF, "aws_dynamodb_table"):
        assert table["billing_mode"] == "PAY_PER_REQUEST", f"{name}: provisioned capacity costs by the hour"


def test_dlq_alarm_reaches_a_person():
    alarms = {n: b for _, n, b in resources(TF, "aws_cloudwatch_metric_alarm")}
    assert "aws_sns_topic.alerts.arn" in str(alarms["dlq_not_empty"]["alarm_actions"])
    [(_, _, subscription)] = resources(TF, "aws_sns_topic_subscription")
    assert subscription["protocol"] == "email"


def test_lambda_handler_exists():
    [(_, _, function)] = resources(TF, "aws_lambda_function")
    module, func = function["handler"].split(".")
    source = (ROOT / "aws" / "lambda" / "create_order" / "src" / f"{module}.py").read_text(encoding="utf-8")
    assert f"def {func}(" in source


def test_state_bucket_is_private_versioned_and_tls_only():
    types = {t for t, _, _ in resources(TF / "bootstrap")}
    assert {"aws_s3_bucket_versioning", "aws_s3_bucket_public_access_block", "aws_s3_bucket_policy",
            "aws_s3_bucket_server_side_encryption_configuration"} <= types


def test_files_with_account_details_are_git_ignored():
    """Guardrail 3: tfvars (e-mail), backend.hcl (bucket with the account id), state and plans."""
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    for pattern in ("*.tfvars", "backend.hcl", "*.tfstate", ".terraform/", "aws/terraform/build/"):
        assert pattern in ignored, f"{pattern} must be in .gitignore"
    assert "!*.example.tfvars" in ignored


ACCOUNT_ID = r"\b\d{12}\b"


def test_the_salesforce_secret_never_passes_through_terraform():
    """Guardrail 3: placeholder secret, auth parameters ignored after creation, no secret variable."""
    [(_, _, connection)] = resources(TF, "aws_cloudwatch_event_connection")
    client = connection["auth_parameters"][0]["oauth"][0]["client_parameters"][0]
    assert not client["client_secret"].startswith("${"), "the secret must not come from a variable"
    assert "auth_parameters" in str(connection["lifecycle"][0]["ignore_changes"])
    variables = " ".join(open(TF / "variables.tf", encoding="utf-8").read().split()).lower()
    assert 'variable "salesforce_client_secret"' not in variables
    assert "secret" not in (TF / "terraform.example.tfvars").read_text(encoding="utf-8").split("The consumer SECRET")[0].lower()


def test_the_answer_goes_to_salesforce_as_the_contract_body():
    targets = {n: b for _, n, b in resources(TF, "aws_cloudwatch_event_target")}
    answer = targets["order_created_salesforce"]
    assert answer["input_path"] == "$.detail", "the detail is the Order_Created__e body"
    assert "order_answer_dlq" in str(answer["dead_letter_config"])
    [(_, _, destination)] = resources(TF, "aws_cloudwatch_event_api_destination")
    assert destination["invocation_endpoint"].endswith("/sobjects/Order_Created__e")
    assert destination["http_method"] == "POST"


def test_eventbridge_may_only_invoke_the_one_api_destination():
    [(_, _, doc)] = [d for d in load(TF)["data"] if d[0] == "aws_iam_policy_document" and d[1] == "invoke_salesforce"]
    [statement] = doc["statement"]
    assert statement["actions"] == ["events:InvokeApiDestination"]
    assert statement["resources"] == ["${aws_cloudwatch_event_api_destination.order_created[0].arn}"]


def test_the_answer_dlq_alarm_reaches_a_person():
    alarms = {n: b for _, n, b in resources(TF, "aws_cloudwatch_metric_alarm")}
    assert "aws_sns_topic.alerts.arn" in str(alarms["answer_dlq_not_empty"]["alarm_actions"])


def publishable_files():
    """Files git would publish: tracked or new, minus what .gitignore excludes."""
    import subprocess
    try:
        out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                             cwd=ROOT, capture_output=True, text=True, check=True).stdout
        return [ROOT / line for line in out.splitlines() if line]
    except (OSError, subprocess.CalledProcessError):  # no git: approximate .gitignore
        skip = {"backend.hcl", "terraform.tfvars"}
        return [p for p in ROOT.rglob("*") if p.is_file() and ".terraform" not in p.parts
                and ".git" not in p.parts and p.name not in skip]


def test_no_account_id_in_files_that_reach_github():
    """Guardrail 3: the account id lives only in git-ignored files (backend.hcl, state)."""
    import re
    for path in publishable_files():
        if path.is_file() and path.suffix in (".tf", ".hcl", ".tfvars", ".json", ".md", ".py", ".yml"):
            text = path.read_text(encoding="utf-8", errors="replace")
            assert not re.search(ACCOUNT_ID, text), f"{path.relative_to(ROOT)}: account id"


def test_the_scan_would_catch_a_leak():
    import re
    fake = "1234567890" + "12"  # built at run time, so this file does not trip the scan itself
    assert re.search(ACCOUNT_ID, f'bucket = "order-events-tfstate-{fake}"')
    assert re.search(ACCOUNT_ID, f"arn:aws:iam::{fake}:user/x")
