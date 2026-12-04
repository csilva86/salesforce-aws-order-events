# aws/

| Folder | What |
| --- | --- |
| [`lambda/create_order/src/`](lambda/create_order/src) | Python Lambda, no third-party dependencies. `contract.py` validates `Opportunity_Won__e`; `handler.py` writes one order per opportunity and publishes the answer. |
| [`terraform/bootstrap/`](terraform/bootstrap) | S3 bucket for the Terraform state (private, versioned, encrypted, TLS only), the GitHub OIDC provider and the two pipeline roles. Applied by hand, never by the pipeline. |
| [`terraform/`](terraform) | Everything else (below). State in the bootstrap bucket, locked with an S3 lock file. |
| [`events/`](events) | Sample events for manual tests (`aws events put-events`). |

## What Terraform creates (M3)

| Resource | Why |
| --- | --- |
| Event bus `order-events-sandbox` | Manual tests and drills, before (and besides) Event Relay. |
| Rule `opportunity-won-to-queue` | Sends `Opportunity_Won__e` to the queue; undeliverable events go to the DLQ. |
| SQS `create-order` + `create-order-dlq` | Buffer and retries; after 3 failures a message waits 14 days in the DLQ. |
| Lambda `create-order` | Python 3.13, arm64, 128 MB, at most 2 running at a time. |
| DynamoDB `orders` | The "ERP": one item per order, one counter per year. On demand. |
| Event bus `orders` | Where the Lambda publishes `OrderCreated` (M4 connects it to Salesforce). |
| SNS `order-events-alerts` + 2 alarms | E-mail when the DLQ is not empty or the Lambda crashes. |

## What Terraform adds in M4

Set in `terraform.tfvars` (git-ignored): `salesforce_event_source_name`, `salesforce_my_domain_url`,
`salesforce_client_id`. Then Terraform also creates:

| Resource | Why |
| --- | --- |
| Partner event bus (from the Event Relay source) + the same rule | Real `Opportunity_Won__e` from Salesforce reach the queue. |
| Connection `salesforce` | OAuth client credentials. Created with a placeholder secret; the real one is typed once in the console and Terraform never reads or changes it (guardrail 3). |
| API destination `salesforce-order-created` | `POST /services/data/v65.0/sobjects/Order_Created__e`, at most 10 per second. |
| Role `eventbridge-invoke-salesforce` | May invoke that one API destination, nothing else. |
| Rule `order-created-to-salesforce` | Sends `OrderCreated`'s detail (the contract body) to Salesforce, retrying for up to a day. |
| SQS `order-answer-dlq` + alarm | Answers Salesforce did not accept are kept 14 days, with an e-mail. |

## Costs (guardrail 1)

Everything is on demand: idle, it costs nothing. The budget of US$ 5/month with alerts was created
by hand in M0 (account level). Point-in-time recovery on the table is off on purpose (it has a monthly price).

## Tear down

```bash
terraform destroy          # in aws/terraform
```

The state bucket survives (`prevent_destroy`): it holds the history. Delete it by hand only if the
project is over.
