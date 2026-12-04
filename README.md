# salesforce-aws-order-events

When an opportunity is won in Salesforce, AWS creates the order in the "ERP" and sends the order
number back to the opportunity, in seconds, through events only. No point-to-point integration
code: Salesforce does not know a Lambda exists, and the Lambda holds no Salesforce credentials.

> **Status: M5, pipeline.** Winning an opportunity in Salesforce creates the order in the AWS
> "ERP" and the order number appears on the opportunity a few seconds later (M4). Infrastructure
> now changes only through GitHub Actions, with approval (M5). Proof and showcase (M6) come next.
> See [Roadmap](#roadmap).

## How it works

```mermaid
flowchart LR
    subgraph SF["Salesforce · Developer Org"]
        O1["Opportunity<br/>Closed Won"] --> E1["Opportunity_Won__e"]
        E2["Order_Created__e"] --> O2["Opportunity<br/>order number + status"]
    end
    subgraph AWS["AWS · Terraform"]
        B1["EventBridge<br/>partner bus"] --> Q["SQS<br/>+ dead-letter queue"]
        Q --> L["Lambda<br/>create_order"]
        L --> D[("DynamoDB<br/>orders")]
        L --> B2["EventBridge<br/>orders bus"]
        B2 --> A["API destination<br/>OAuth client credentials"]
    end
    E1 -- "Event Relay" --> B1
    A -- "REST: publish event" --> E2
```

1. An Apex trigger publishes `Opportunity_Won__e` once, when an opportunity reaches Closed Won.
2. **Event Relay** delivers it to Amazon EventBridge; a rule sends it to an SQS queue.
3. The **Lambda** writes the order in DynamoDB only if that opportunity has no order yet, and
   publishes `OrderCreated` on the `orders` bus.
4. An **API destination** posts `Order_Created__e` to Salesforce with OAuth client credentials, as
   an integration user that can do nothing else.
5. An Apex trigger writes the order number and status on the opportunity.

The two events are defined once, as JSON Schema, in [`contracts/`](contracts). Both sides are
tested against the same files.

## Guardrails

These five rules shape every part of the project. They are enforced by code or configuration,
not by asking nicely.

| # | Guardrail | How it is enforced |
| --- | --- | --- |
| 1 | **Cost has a ceiling.** | A US$ 5/month budget with alerts at 50%, 80% and 100%. Everything is on demand; nothing runs around the clock. Every resource is tagged. `terraform destroy` removes it all. |
| 2 | **Least privilege.** | Each IAM role does one job on named resources. The Salesforce integration user may only publish `Order_Created__e`. Checkov and the guardrail tests block over-broad policies in CI; the pipeline's own roles are split into read-only (plan) and scoped write (apply). |
| 3 | **No secrets stored.** | Not in git, CI or Terraform state. GitHub Actions reaches AWS through OIDC, and its logs show no account values (the repository is public); local work uses `aws login`. gitleaks scans every push. The Salesforce client secret is typed once into the EventBridge connection. The Claude Code hook blocks commands that print secrets or tokens. |
| 4 | **No lost or duplicate orders.** | SQS with a dead-letter queue and an alarm; a conditional write keeps one order per opportunity. Tests prove both (M3). |
| 5 | **Changes go through the pipeline.** | A [Claude Code hook](.claude/hooks/guard_changes.py) lets Claude plan, test and validate, but blocks `terraform apply/destroy`, AWS write commands, Salesforce deploys without tests, anonymous Apex and data writes. Pull requests show the plan (read-only role); apply runs after merge, only once the consultant approves the `production` environment. |

## Repository

| Path | What is there |
| --- | --- |
| [`CLAUDE.md`](CLAUDE.md) | Guardrails and conventions for Claude Code |
| [`.claude/hooks/guard_changes.py`](.claude/hooks/guard_changes.py) | Guardrails 3 and 5, in code |
| [`contracts/`](contracts) | JSON Schema of both events, with valid and invalid examples |
| [`salesforce/`](salesforce) | Salesforce DX project (M2, M4) |
| [`aws/`](aws) | Lambda code and Terraform (M3–M5) |
| [`.github/`](.github) | CI and Deploy workflows, plan summary script |
| [`tests/`](tests) | Hook, contract, Salesforce metadata, Lambda (moto), Terraform guardrail and workflow tests |
| [`docs/`](docs) | Setup, demo and teardown |

## Getting started

```bash
python -m pip install -r requirements-dev.txt
python -m pytest tests -q
```

Account and tool setup: [`docs/setup.md`](docs/setup.md).

## Roadmap

- [x] **M0** Accounts and tools: AWS account with MFA and budget, `aws login`, Terraform, Event Relay available in the org
- [x] **M1** Skeleton: guardrails, Claude Code hook, event contracts, tests, CI
- [x] **M2** Salesforce outbound: `Opportunity_Won__e`, channel, Apex trigger, ERP fields, Apex tests
- [x] **M3** AWS core: Terraform state, sandbox bus rule, SQS + DLQ, Lambda, DynamoDB, alarms
- [x] **M4** Relay and return: Event Relay, integration user, API destination, `Order_Created__e`
- [x] **M5** Pipeline: GitHub OIDC roles (plan read-only, apply scoped), CI (tests, fmt, validate, Checkov, gitleaks, plan), CD (apply with approval)
- [ ] **M6** Proof: failure drill (DLQ → alarm → replay), demo, Org Assessment run on the integration's permissions

## License

[MIT](LICENSE)
