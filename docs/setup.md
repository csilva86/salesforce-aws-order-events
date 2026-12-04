# Setup

## M0 · Accounts and tools (done once)

**AWS account**
1. A new AWS account on the Free plan, used only for this project.
2. MFA on the root user; no access keys for root.
3. An IAM user for day-to-day work, with MFA. Not AWS Organizations or IAM Identity Center:
   joining an Organization moves a Free-plan account to the Paid plan and its credits expire.
4. A monthly budget of US$ 5 with e-mail alerts at 50%, 80% and 100%.
5. Region `us-east-1` for everything.

**Tools (Windows)**
- AWS CLI v2 2.32 or newer. Sign in without access keys: `aws login --profile csllabs`, then
  `aws sts get-caller-identity --profile csllabs`.
- Terraform 1.9 or newer.
- Salesforce CLI, Python 3.12+, Git, Claude Code.

**Salesforce**
- Developer Edition org; Setup → Event Relays opens (the feature is available).

## M1 · Repository

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

## M2 · Salesforce outbound

```bash
cd salesforce
sf project deploy start --source-dir force-app --test-level RunSpecifiedTests --tests OpportunityWonPublisherTest --target-org <alias>
```

Assign the permission set **ERP Order Fields (read)**, add **ERP Order Number** and
**ERP Order Status** to the Opportunity layout, then win an opportunity: the status becomes
`Pending`. Details in [`salesforce/README.md`](../salesforce/README.md).

## M3 · AWS core

Run these in **your own terminal** (PowerShell), from the repository root. Claude Code cannot run
`terraform apply`: the hook blocks it.

**1. Sign in**

```powershell
aws login --profile csllabs
$env:AWS_PROFILE = "csllabs"
aws sts get-caller-identity
```

If Terraform says `No valid credential sources found`, check `$env:AWS_PROFILE` (it only lasts
for the PowerShell window where it was set). If it is set and the error stays, the AWS provider
cannot read `aws login` yet: create a bridge profile that asks the CLI for the short-lived
credentials (no key is stored) and use it:

```powershell
aws configure set credential_process "aws configure export-credentials --profile csllabs --format process" --profile csllabs-tf
aws configure set region us-east-1 --profile csllabs-tf
$env:AWS_PROFILE = "csllabs-tf"
```

**2. State bucket (once)**

```powershell
cd aws/terraform/bootstrap
terraform init
terraform apply        # type yes; note the output state_bucket
cd ..
```

**3. Settings (git-ignored files)**

```powershell
Copy-Item backend.example.hcl backend.hcl              # put the state_bucket name in it
Copy-Item terraform.example.tfvars terraform.tfvars    # put your e-mail in it
```

**4. Create the infrastructure**

```powershell
terraform init "-backend-config=backend.hcl"   # quotes: PowerShell splits arguments at the dot
terraform plan -out=tfplan
terraform apply tfplan
```

Confirm the e-mail "AWS Notification - Subscription Confirmation", or the alarms reach no one.

**5. Test by hand**

```powershell
aws events put-events --entries file://../events/opportunity-won.sample.json
aws logs tail /aws/lambda/create-order --since 5m
aws dynamodb get-item --table-name orders --key file://../events/order-key.json
```

The log shows `opportunity 006Hs00001AbCdEIAV → order ORD-2026-000001` and the table has the order.
Send the same event again: the log says the order already exists, and no second order is created.
Send `opportunity-won-invalid.sample.json`: the log shows the rejection (no amount) and no order.

## M4 · Relay and return

The order matters: each step needs the one before. Steps marked **Setup** are clicks in
Salesforce; **console** are clicks in AWS. They hold account-specific values (account id,
consumer key and secret), which is why they are not in the repository.

**1. Deploy the Salesforce side of the way back** (from `salesforce/`)

```powershell
sf project deploy start --source-dir force-app --test-level RunSpecifiedTests --tests OpportunityWonPublisherTest --tests OrderCreatedHandlerTest --target-org <alias>
sf org assign permset --name ERP_Order_Fields_Read --target-org <alias>
```

Add **ERP Order Message** to the Opportunity layout, next to the other two ERP fields.

**2. Integration user (Setup → Users → New User)**

| Field | Value |
| --- | --- |
| Last name | AWS Order Events |
| Username | something unique, for example `aws-order-events@<your-domain>.example` |
| User license | **Salesforce Integration** |
| Profile | **Minimum Access - API Only Integrations** |

Then, on the user: **Permission Set License Assignments → Edit → Salesforce API Integration**,
and **Permission Set Assignments → Edit → Order Events Integration**. This user can do one thing:
publish `Order_Created__e`.

**3. External Client App (Setup → External Client App Manager → New External Client App)**

1. Name `AWS Order Events`, your e-mail as contact, distribution **Local**.
2. **Enable OAuth**. Callback URL: `https://login.salesforce.com/services/oauth2/success`
   (required by the form, not used). Scope: **Manage user data via APIs (api)**.
3. Check **Enable Client Credentials Flow**. Save.
4. **Policies → Edit → OAuth Policies**: check **Enable Client Credentials Flow** and set
   **Run As** to the integration user from step 2. Save.
5. **Settings → OAuth Settings → Consumer Key and Secret**. Copy the **key** into
   `aws/terraform/terraform.tfvars` (`salesforce_client_id`). Keep the **secret** for step 7;
   do not save it in any file.

**4. Named Credential for the relay (Setup → Named Credentials → New ▾ → New Legacy)**

| Field | Value |
| --- | --- |
| Label | AWS US-EAST-1 |
| Name | `AWS_US_EAST_1` |
| URL | `arn:aws:US-EAST-1:<your 12-digit account id>` (region in capitals) |
| Identity Type | Named Principal |
| Authentication Protocol | No Authentication |

It holds no AWS key: Salesforce is an EventBridge partner.

**5. Event Relay (Setup → Event Relays → New Event Relay)**

Name `Order Events to AWS`, Named Credential `AWS_US_EAST_1`, channel **Order Events**
(`Order_Events__chn`). Save. The relay starts **stopped**, and AWS now has a pending partner
event source.

**6. Terraform: partner bus and the way back** (from `aws/terraform`)

```powershell
aws events list-event-sources --query "EventSources[].Name"
```

Put that name in `terraform.tfvars` (`salesforce_event_source_name`), with
`salesforce_my_domain_url` (Setup → My Domain, `https://...my.salesforce.com`) and the
`salesforce_client_id` from step 3. Then:

```powershell
terraform plan -out=tfplan
terraform apply tfplan
```

**7. Consumer secret (AWS console → EventBridge → Integration → Connections → salesforce → Edit)**

Paste the consumer secret from step 3 into **Client secret** and save. After a few seconds the
connection shows **Authorized**. If it shows **Deauthorized**, the key, the secret or the Run As
user is wrong.

**8. Start the relay (Setup → Event Relays → Order Events to AWS → Start)**

**9. Test**

- Win an opportunity with an amount: in a few seconds **ERP Order Number** shows `ORD-2026-...`
  and **ERP Order Status** shows `Created`.
- Win an opportunity without an amount: **ERP Order Status** shows `Rejected` and
  **ERP Order Message** says why.
- If nothing arrives: `aws logs tail /aws/lambda/create-order --since 10m` shows whether the event
  reached AWS; the alarm e-mails say whether an answer was refused by Salesforce.

## M5 · Pipeline

From here on, infrastructure changes reach AWS only through GitHub Actions: a pull request shows
the plan; the merge applies it after your approval. No access key exists: GitHub gets short-lived
credentials through OIDC.

**1. Pipeline roles (bootstrap, once, by you)** — from `aws/terraform/bootstrap`:

```powershell
terraform plan -out=tfplan      # 1 OIDC provider, 2 roles, 3 role policies; the state bucket gets one small change
terraform apply tfplan
terraform output
```

| Role | Who can assume it | What it can do |
| --- | --- | --- |
| `github-plan` | Pull requests of this repository | Read only (Describe/Get/List and the state file) |
| `github-apply` | The `production` environment of this repository | Change this project's resources, named one by one; never read a secret |

The bootstrap stays out of the pipeline on purpose: it holds the pipeline's own permissions.

**2. Repository secrets** (GitHub → Settings → Secrets and variables → Actions → New repository secret)

| Secret | Value |
| --- | --- |
| `AWS_PLAN_ROLE_ARN` | `github_plan_role_arn` from step 1 |
| `AWS_APPLY_ROLE_ARN` | `github_apply_role_arn` from step 1 |
| `TF_STATE_BUCKET` | the bucket in `aws/terraform/backend.hcl` |
| `TF_VAR_ALERT_EMAIL` | from `terraform.tfvars` |
| `TF_VAR_SALESFORCE_EVENT_SOURCE_NAME` | from `terraform.tfvars` |
| `TF_VAR_SALESFORCE_MY_DOMAIN_URL` | from `terraform.tfvars` |
| `TF_VAR_SALESFORCE_CLIENT_ID` | from `terraform.tfvars` |

All of them are secrets, even the ones that are not really secret: the repository is public, so are
the Actions logs, and GitHub masks secrets in them.

**3. Approval** (GitHub → Settings → Environments → New environment → `production`)

- **Required reviewers**: yourself. Leave "Prevent self-review" off: you are the only maintainer.
- **Deployment branches and tags**: Selected branches → `main`.

**4. Protect `main`** (Settings → Rules → Rulesets → New branch ruleset, target `main`)

Require a pull request before merging, and require the status checks `tests`, `terraform`,
`checkov` and `secrets`.

**5. First run**

```powershell
git checkout -b pipeline-check
# change something harmless in aws/terraform, for example an alarm description
git commit -am "Pipeline check"
git push -u origin pipeline-check
```

Open the pull request: CI runs the checks and the plan; the job page shows a summary with the
resources that would change (names only, no values). Merge it: **Deploy** waits for your approval
(Actions → Deploy → Review deployments → Approve), then applies.

If the plan fails with `AccessDenied` on a read action, the read-only role is missing that
permission: add it to `read_for_plan` in `bootstrap/github.tf` and apply the bootstrap again.

From now on, do not run `terraform apply` in `aws/terraform` on your machine.
