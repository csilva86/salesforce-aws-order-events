"""
Tests for .claude/hooks/guard_changes.py (guardrails 3 and 5): Claude may read, plan and test,
but it cannot change the AWS account or the Salesforce org on its own, nor read secrets.
Each test runs the hook exactly as Claude Code does: JSON on stdin, exit code 0 or 2.
"""
import json
import pathlib
import subprocess
import sys

import pytest

HOOK = pathlib.Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "guard_changes.py"

if not HOOK.exists():
    pytest.fail(f"Hook not found: {HOOK}. The .claude folder must sit at the repository root.",
                pytrace=False)


def run(command, tool="Bash"):
    event = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"command": command},
             "cwd": "C:/Users/demo/OneDrive/Área de Trabalho/salesforce-aws-order-events"}
    result = subprocess.run([sys.executable, str(HOOK)], capture_output=True,
                            input=json.dumps(event, ensure_ascii=False).encode("utf-8"))
    return result.returncode, result.stderr.decode("utf-8", errors="replace")


ALLOWED = [
    "terraform init",
    "terraform -chdir=aws/terraform plan -out=tfplan",
    "terraform fmt -check -recursive",
    "terraform validate",
    "terraform state list",
    "terraform output -json",
    "terraform -version",
    "aws sts get-caller-identity --profile csllabs",
    "aws events list-rules --event-bus-name orders --profile csllabs",
    "aws lambda list-functions",
    "aws dynamodb get-item --table-name orders --key file://key.json",
    "aws logs tail /aws/lambda/create_order --since 10m",
    "aws s3 ls",
    "aws sqs get-queue-attributes --queue-url https://sqs.us-east-1.amazonaws.com/1/q --attribute-names All",
    "aws --profile csllabs --region us-east-1 cloudwatch describe-alarms",
    "aws events test-event-pattern --event-pattern file://p.json --event file://e.json",
    "sf project deploy start --source-dir salesforce/force-app --test-level RunLocalTests --target-org dev",
    "sf project deploy start --dry-run --source-dir salesforce/force-app",
    "sf project deploy validate --source-dir salesforce/force-app --test-level RunLocalTests",
    "sf apex run test --test-level RunLocalTests --wait 10",
    "sf data query --query 'SELECT Id FROM Opportunity LIMIT 1'",
    "sf project retrieve start --metadata ApexClass",
    "sf org list",
    "python -m pytest tests -q",
    "git status",
    "terraform plan 2>&1",
]

BLOCKED = [
    ("terraform apply", "pipeline"),
    ("terraform apply -auto-approve tfplan", "pipeline"),
    ("terraform -chdir=aws/terraform apply", "pipeline"),
    ("terraform destroy", "pipeline"),
    ("terraform import aws_s3_bucket.state my-bucket", "pipeline"),
    ("terraform state rm aws_lambda_function.create_order", "pipeline"),
    ("terraform force-unlock 123", "pipeline"),
    ("terraform workspace new prod", "pipeline"),
    ("cd aws/terraform && terraform apply", "pipeline"),
    ("terraform.exe apply", "pipeline"),
    ("aws lambda invoke --function-name create_order out.json", "changes the AWS account"),
    ("aws lambda delete-function --function-name create_order", "changes the AWS account"),
    ("aws events put-events --entries file://e.json", "changes the AWS account"),
    ("aws events update-connection --name salesforce", "changes the AWS account"),
    ("aws s3 rm s3://bucket/key", "changes the AWS account"),
    ("aws s3 cp state.tfstate s3://bucket/", "changes the AWS account"),
    ("aws iam attach-role-policy --role-name r --policy-arn a", "changes the AWS account"),
    ("aws secretsmanager get-secret-value --secret-id events!connection/salesforce", "secret"),
    ("aws ssm get-parameter --name /x --with-decryption", "secret"),
    ("aws configure export-credentials --profile csllabs", "secret"),
    ("aws configure get aws_secret_access_key", "secret"),
    ("aws iam create-access-key --user-name ci", "secret"),
    ("aws login --profile csllabs", "consultant"),
    ("aws --profile csllabs lambda invoke --function-name f o.json", "changes the AWS account"),
    ("sf project deploy start --source-dir salesforce/force-app", "must run tests"),
    ("sf project deploy start --test-level NoTestRun", "must run tests"),
    ("sf project deploy quick --job-id 0Af", "without running tests"),
    ("sf project delete source --metadata ApexClass:X", "deletes metadata"),
    ("sf apex run --file script.apex", "anonymous Apex"),
    ("sf data delete record --sobject Opportunity --record-id 006", "writes records"),
    ("sf data update record --sobject Opportunity", "writes records"),
    ("sf data import tree --files x.json", "writes records"),
    ("sf org display --target-org dev", "access token"),
    ("sf org display --json", "access token"),
    ("sf org list auth", "access tokens"),
    ("sfdx force:source:deploy", "retired"),
    ("git status && terraform apply", "pipeline"),
]


@pytest.mark.parametrize("command", ALLOWED)
def test_allowed(command):
    code, err = run(command)
    assert code == 0, err


@pytest.mark.parametrize("command, reason", BLOCKED)
def test_blocked(command, reason):
    code, err = run(command)
    assert code == 2
    assert reason in err


def test_powershell_is_checked_too():
    assert run("terraform apply", tool="PowerShell")[0] == 2


def test_other_tools_are_not_its_business():
    assert run("terraform apply", tool="Read")[0] == 0


def test_unreadable_input_blocks():
    result = subprocess.run([sys.executable, str(HOOK)], capture_output=True, input=b"not json")
    assert result.returncode == 2
