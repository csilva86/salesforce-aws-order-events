#!/usr/bin/env python3
"""
Guardrails 3 and 5 for Claude Code — CHANGES GO THROUGH THE PIPELINE, SECRETS STAY OUT OF REACH.

Claude Code runs this script before every Bash and PowerShell call (see .claude/settings.json).
Claude may read, plan, test and validate. It may not change the AWS account or the Salesforce org
on its own, and it may not read secrets.

Terraform  allowed: init, plan, validate, fmt, show, output, providers, version, graph,
                    state list/show, workspace list/show
           blocked: apply, destroy, import, taint, untaint, state mv/rm/push/replace-provider,
                    force-unlock, workspace new/delete/select, login, and anything else
AWS CLI    allowed: read operations (get-*, list-*, describe-*, head-*, s3 ls, logs tail,
                    logs filter-log-events, sts get-caller-identity, events test-event-pattern)
           blocked: everything that writes, invokes or deletes, and reading secrets
                    (secretsmanager get-secret-value, ssm get-parameter(s) --with-decryption,
                    configure export-credentials / get of a secret key)
Salesforce allowed: queries, describes, retrieves, Apex test runs, validate-only deploys
           blocked: a deploy without tests (--test-level must be RunLocalTests or
                    RunSpecifiedTests), project delete, data writes, anonymous Apex, org delete,
                    and `org display` / `org list auth` (they print access tokens)

Exit codes (Claude Code hook contract): 0 allowed, 2 blocked (stderr is shown to Claude).
"""
import json
import re
import shlex
import sys

SEGMENT_SPLIT = re.compile(r"\s*(?:&&|\|\||;|\||\n)\s*")
REDIRECTION = re.compile(r"^\d?>>?&?\d?$|^\d?>>?&?\S+$|^<$")

TERRAFORM_ALLOWED = {"init", "plan", "validate", "fmt", "show", "output", "providers", "version",
                     "graph", "-version", "-help", "--version", "--help", "console", "test"}
TERRAFORM_STATE_READ = {"list", "show"}
TERRAFORM_WORKSPACE_READ = {"list", "show"}

AWS_READ_PREFIXES = ("get-", "list-", "describe-", "head-", "batch-get-", "lookup-", "search-",
                     "test-", "validate-", "estimate-", "simulate-")
AWS_READ_COMMANDS = {("s3", "ls"), ("logs", "tail"), ("logs", "filter-log-events"),
                     ("sts", "get-caller-identity"), ("configure", "list"),
                     ("configure", "list-profiles")}
AWS_SECRET_COMMANDS = {("secretsmanager", "get-secret-value"), ("secretsmanager", "batch-get-secret-value"),
                       ("configure", "export-credentials"), ("sts", "get-session-token"),
                       ("sts", "assume-role"), ("sts", "get-federation-token"),
                       ("iam", "create-access-key"), ("lambda", "get-function")}
AWS_GLOBAL_WITH_VALUE = {"--profile", "--region", "--output", "--endpoint-url", "--query",
                         "--cli-read-timeout", "--cli-connect-timeout", "--color", "--ca-bundle"}

SF_DEPLOY_TEST_LEVELS = {"runlocaltests", "runspecifiedtests"}
SF_BLOCKED = {
    ("project", "delete"): "it deletes metadata from the org",
    ("project", "deploy", "quick"): "it deploys without running tests here",
    ("project", "deploy", "resume"): "it resumes a deploy whose tests cannot be checked here",
    ("org", "delete"): "it deletes an org",
    ("org", "display"): "it prints the org's access token (guardrail 3)",
    ("org", "list", "auth"): "it prints access tokens (guardrail 3)",
    ("org", "logout"): "it signs the consultant out",
}
SF_DATA_WRITES = {"create", "update", "delete", "upsert", "import", "bulk", "tree"}


class Blocked(Exception):
    pass


def block(message):
    raise Blocked(message)


def words_of(segment):
    try:
        words = shlex.split(segment, posix=True)
    except ValueError:
        block("could not parse the command; write it without unbalanced quotes")
    words = [w for w in words if not REDIRECTION.match(w)]
    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
        words = words[1:]
    return words


def program_name(word):
    name = word.replace("\\", "/").rsplit("/", 1)[-1].lower()
    for ext in (".exe", ".cmd", ".bat", ".ps1"):
        if name.endswith(ext):
            name = name[: -len(ext)]
    return name


def positional(args, with_value=()):
    """Arguments that are not flags (skipping the value of flags that take one)."""
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a.startswith("-"):
            if "=" not in a and a in with_value:
                skip = True
            continue
        out.append(a)
    return out


def check_terraform(args):
    pos = [a for a in args if not a.startswith("-chdir")]
    sub = next((a for a in pos if not a.startswith("-")), None)
    if sub is None:
        return
    rest = pos[pos.index(sub) + 1:]
    if sub in TERRAFORM_ALLOWED:
        return
    if sub == "state" and rest[:1] and rest[0] in TERRAFORM_STATE_READ:
        return
    if sub == "workspace" and rest[:1] and rest[0] in TERRAFORM_WORKSPACE_READ:
        return
    block(f"`terraform {sub}` changes infrastructure or state. Changes go through the pipeline "
          f"(guardrail 5): open a pull request with the plan; apply runs after merge, with approval.")


def check_aws(args):
    lowered = [a.lower() for a in args]
    pos = positional(lowered, AWS_GLOBAL_WITH_VALUE)
    if not pos:
        return
    if pos[0] == "login":
        block("`aws login` is for the consultant in their own terminal: it signs in as them.")
    service, op = pos[0], (pos[1] if len(pos) > 1 else "")
    if (service, op) in AWS_SECRET_COMMANDS:
        block(f"`aws {service} {op}` reads or creates a secret or credential (guardrail 3).")
    if service == "ssm" and op in ("get-parameter", "get-parameters", "get-parameters-by-path") \
            and "--with-decryption" in lowered:
        block("decrypting an SSM parameter reads a secret (guardrail 3).")
    if service == "configure" and op == "get" and any("secret" in a or "token" in a for a in pos[2:]):
        block("reading a stored key or token prints a secret (guardrail 3).")
    if (service, op) in AWS_READ_COMMANDS or op.startswith(AWS_READ_PREFIXES):
        return
    block(f"`aws {service} {op}` changes the AWS account. Changes go through Terraform and the "
          f"pipeline (guardrail 5); read-only commands (get-, list-, describe-...) are allowed.")


def check_sf(args):
    lowered = [a.lower() for a in args]
    pos = positional(lowered, {"--target-org", "-o", "--test-level", "-l", "--source-dir", "-d",
                               "--metadata", "-m", "--manifest", "-x", "--tests", "-t",
                               "--wait", "-w", "--query", "-q", "--file", "-f", "--sobject",
                               "-s", "--api-version", "--output-dir", "-r", "--class-names",
                               "-n", "--suite-names", "--result-format", "--alias", "-a",
                               "--instance-url", "-r"})
    for key, why in SF_BLOCKED.items():
        if tuple(pos[: len(key)]) == key:
            block(f"`sf {' '.join(key)}` is blocked: {why}.")
    if pos[:2] == ["apex", "run"] and pos[2:3] != ["test"]:
        block("`sf apex run` is blocked: anonymous Apex can change data. Apex tests "
              "(`sf apex run test`) are allowed.")
    if pos[:1] == ["data"] and len(pos) > 1 and pos[1] in SF_DATA_WRITES:
        block(f"`sf data {pos[1]}` writes records. Test data comes from Apex tests or the "
              f"consultant (guardrail 5).")
    if pos[:3] == ["project", "deploy", "start"]:
        if "--dry-run" in lowered:
            return
        level = None
        for i, a in enumerate(lowered):
            if a in ("--test-level", "-l") and i + 1 < len(lowered):
                level = lowered[i + 1]
            elif a.startswith("--test-level="):
                level = a.split("=", 1)[1]
        if level not in SF_DEPLOY_TEST_LEVELS:
            block("a deploy must run tests: add `--test-level RunLocalTests` (or RunSpecifiedTests "
                  "with --tests), or use `--dry-run` to validate only (guardrail 5).")


def check_command(command):
    for segment in SEGMENT_SPLIT.split(command or ""):
        if not segment.strip():
            continue
        words = words_of(segment)
        if not words:
            continue
        program, args = program_name(words[0]), words[1:]
        if program == "terraform":
            check_terraform(args)
        elif program == "aws":
            check_aws(args)
        elif program in ("sf", "sfdx"):
            if program == "sfdx":
                block("use `sf`, not the retired `sfdx`, so this guard can read the command.")
            check_sf(args)


def main():
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except Exception:
        print("BLOCKED by change guardrail: could not read the hook input.", file=sys.stderr)
        sys.exit(2)
    if event.get("tool_name") not in ("Bash", "PowerShell"):
        sys.exit(0)
    try:
        check_command((event.get("tool_input") or {}).get("command", ""))
    except Blocked as e:
        print(f"BLOCKED by change guardrail: {e}", file=sys.stderr)
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
