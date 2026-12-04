"""
Guardrails 3 and 5 in the pipeline itself: GitHub Actions reaches AWS through OIDC only, the plan
runs with the read-only role, apply needs the approved "production" environment, and the public
logs do not show account values. Also: every Checkov exception carries its reason.
"""
import json
import pathlib
import re
import subprocess
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def workflow(name):
    data = yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))
    data["on"] = data.pop(True, data.get("on"))  # YAML 1.1 reads the key `on` as True
    return data


def steps_using(job, action):
    return [s for s in job["steps"] if s.get("uses", "").startswith(action)]


@pytest.mark.parametrize("name", [p.name for p in WORKFLOWS.glob("*.yml")])
def test_no_long_lived_aws_keys(name):
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    assert "AWS_ACCESS_KEY_ID" not in text and "AWS_SECRET_ACCESS_KEY" not in text


@pytest.mark.parametrize("name", [p.name for p in WORKFLOWS.glob("*.yml")])
def test_default_permissions_are_read_only(name):
    assert workflow(name)["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("name, job_name, role", [
    ("ci.yml", "plan", "AWS_PLAN_ROLE_ARN"),
    ("deploy.yml", "apply", "AWS_APPLY_ROLE_ARN"),
])
def test_aws_jobs_use_oidc_with_their_own_role(name, job_name, role):
    job = workflow(name)["jobs"][job_name]
    assert job["permissions"] == {"contents": "read", "id-token": "write"}
    [aws] = steps_using(job, "aws-actions/configure-aws-credentials")
    assert aws["with"]["role-to-assume"] == "${{ secrets.%s }}" % role
    assert aws["with"]["mask-aws-account-id"] is True


def test_only_jobs_that_need_aws_get_an_oidc_token():
    for name in ("ci.yml", "deploy.yml"):
        for job_name, job in workflow(name)["jobs"].items():
            if job.get("permissions", {}).get("id-token") == "write":
                assert steps_using(job, "aws-actions/configure-aws-credentials"), job_name


def test_plan_runs_only_on_pull_requests_from_this_repository_without_lock():
    job = workflow("ci.yml")["jobs"]["plan"]
    assert "github.event_name == 'pull_request'" in job["if"]
    assert "head.repo.full_name == github.repository" in job["if"]
    plan = " ".join(s.get("run", "") for s in job["steps"])
    assert "-lock=false" in plan and "terraform apply" not in plan


def test_apply_needs_the_approved_environment_and_never_runs_twice_at_once():
    deploy = workflow("deploy.yml")
    assert deploy["jobs"]["apply"]["environment"] == "production"
    assert deploy["jobs"]["apply"]["needs"] == "checks"
    assert deploy["concurrency"]["cancel-in-progress"] is False
    assert set(deploy["on"]) == {"push", "workflow_dispatch"}
    assert deploy["on"]["push"]["branches"] == ["main"]


def test_bootstrap_is_not_deployed_by_the_pipeline():
    """The pipeline cannot widen its own permissions."""
    paths = workflow("deploy.yml")["on"]["push"]["paths"]
    assert not any("bootstrap" in p or p.endswith("**/*.tf") for p in paths)
    assert "aws/terraform/*.tf" in paths


@pytest.mark.parametrize("name", ["ci.yml", "deploy.yml"])
def test_account_values_come_from_secrets(name):
    """Public repository, public logs: account-specific values are secrets, which GitHub masks."""
    text = (WORKFLOWS / name).read_text(encoding="utf-8")
    assert "vars." not in text
    assert re.search(r"bucket=\$\{\{ secrets\.TF_STATE_BUCKET \}\}", text)
    assert not re.search(r"\b\d{12}\b", text)
    for variable in ("alert_email", "salesforce_event_source_name", "salesforce_my_domain_url", "salesforce_client_id"):
        assert f"TF_VAR_{variable}: ${{{{ secrets.TF_VAR_{variable.upper()} }}}}" in text


def test_checkov_runs_apart_from_the_tests():
    """Checkov ships its own `hcl2` module, which shadows the parser the tests use."""
    jobs = workflow("ci.yml")["jobs"]
    installs = {name: " ".join(s.get("run", "") for s in job["steps"]) for name, job in jobs.items()}
    assert "checkov" in installs["checkov"]
    assert "checkov" not in installs["tests"]


def test_every_checkov_exception_has_a_reason():
    lines = (ROOT / ".checkov.yaml").read_text(encoding="utf-8").splitlines()
    skips = [line for line in lines if re.match(r"\s*-\s*CKV", line)]
    assert skips
    for line in skips:
        assert re.match(r"\s*-\s*CKV\S+\s+#\s*\S.{20,}", line), f"no reason: {line.strip()}"
    for path in (ROOT / "aws" / "terraform").rglob("*.tf"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if "checkov:skip=" in line:
                assert re.search(r"checkov:skip=CKV\w+:.{20,}", line), f"{path.name}: {line.strip()}"


def test_plan_summary_shows_addresses_not_values():
    plan = {"resource_changes": [
        {"address": "aws_sns_topic_subscription.alerts_email",
         "change": {"actions": ["update"], "after": {"endpoint": "person@example.com"}}},
        {"address": "aws_sqs_queue.order_answer_dlq[0]", "change": {"actions": ["create"]}},
        {"address": "aws_lambda_function.create_order", "change": {"actions": ["delete", "create"]}},
        {"address": "aws_dynamodb_table.orders", "change": {"actions": ["no-op"]}},
    ]}
    out = subprocess.run([sys.executable, str(ROOT / ".github" / "scripts" / "plan_summary.py")],
                         input=json.dumps(plan).encode("utf-8"), capture_output=True, check=True).stdout.decode("utf-8")
    assert "person@example.com" not in out
    assert "`aws_sqs_queue.order_answer_dlq[0]`" in out and "♻️ replace" in out
    assert "aws_dynamodb_table.orders" not in out
    assert "➕ 1 create · ✏️ 1 update · ♻️ 1 replace" in out
