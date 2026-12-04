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
