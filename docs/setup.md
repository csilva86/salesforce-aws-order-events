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
