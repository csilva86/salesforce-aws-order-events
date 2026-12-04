# salesforce-aws-order-events

When an opportunity is won in Salesforce, AWS creates the order in the "ERP" and sends the order
number back to the opportunity, all through events. See README.md for the architecture.

## Guardrails (non-negotiable)

1. **Cost has a ceiling.** Everything is on demand (Lambda, SQS, DynamoDB on-demand, EventBridge):
   nothing runs 24 hours. Every AWS resource carries the project tags (`default_tags` in the
   provider). Never add NAT gateways, provisioned capacity, RDS, EC2 or anything with an hourly
   price without the consultant's explicit approval. The account has a US$ 5/month budget.
2. **Least privilege.** Each IAM role does one job and names its resources by ARN: no `"*"` in
   `Resource` for write actions, no `AdministratorAccess`, no `iam:PassRole` on `*`. The Salesforce
   integration user may only publish `Order_Created__e`.
3. **No secrets stored.** Not in git, not in CI, not in Terraform state, not in this conversation.
   GitHub Actions reaches AWS through OIDC. The Salesforce client secret is typed once by the
   consultant into the EventBridge connection; Terraform creates the connection with a placeholder
   and ignores changes to it. Never print or read secrets (`.claude/hooks/guard_changes.py` blocks it).
4. **No lost or duplicate orders.** Events go through SQS with a dead-letter queue; the Lambda
   writes with a condition (one order per opportunity id). Any change to the Lambda keeps the
   tests for "same event twice → one order" and "invalid event → rejected, not lost".
5. **Changes go through the pipeline.** You may run `terraform init/plan/validate/fmt`, read-only
   `aws` commands, Apex tests and validate-only deploys. You may not run `terraform apply/destroy`,
   AWS write commands or Salesforce deploys without tests: the hook blocks them. Infrastructure
   changes reach AWS through a pull request (plan) and the merge (apply, with approval).

## Conventions

- **Contracts first.** The two events are defined in `contracts/*.schema.json`. A field change
  updates the schema, its examples, the Apex and the Lambda in the same commit.
- **Salesforce** lives in `salesforce/` (a Salesforce DX project). Deploy with
  `sf project deploy start --source-dir force-app --test-level RunSpecifiedTests --tests OpportunityWonPublisherTest --tests OrderCreatedHandlerTest` (list every *Test class)
  from `salesforce/`. Not RunLocalTests: the org has unrelated untested triggers that block it.
  Apex runs in user mode (`WITH USER_MODE`, `AccessLevel.USER_MODE`) unless a comment says why not.
- **AWS** lives in `aws/`: Lambda code in `aws/lambda/`, Terraform in `aws/terraform/`. Region
  `us-east-1`, AWS CLI profile `csllabs`. The account id is never written in a file: Terraform
  reads it from `data.aws_caller_identity`.
- **Python** 3.12, tests with pytest; AWS calls in tests use `moto`, never the real account.
- **Pipeline (M5):** `.github/workflows/ci.yml` (tests, fmt/validate, Checkov, gitleaks, plan on
  pull requests) and `deploy.yml` (apply after merge, `production` environment). A new AWS
  resource type needs: the apply role's permission in `bootstrap/github.tf` (by ARN), its read
  actions in `read_for_plan`, an entry in `ALLOWED_RESOURCES` (tests) and a Checkov review. Never
  print Terraform values in a workflow: the logs are public.
- **Tests run before every commit:** `python -m pytest tests -q`.
- Language of code, comments and docs: English.
