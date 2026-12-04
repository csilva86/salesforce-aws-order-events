# aws/

| Folder | What | Milestone |
| --- | --- | --- |
| `lambda/create_order/` | Python Lambda: reads the queue, writes the order once per opportunity, publishes `OrderCreated` | M3 |
| `terraform/bootstrap/` | S3 bucket for Terraform state (run once, by the consultant) | M3 |
| `terraform/` | Partner event bus, rules, SQS + DLQ, Lambda, DynamoDB, alarms, budget, API destination, GitHub OIDC role | M3–M5 |

Region `us-east-1`, AWS CLI profile `csllabs`. Empty for now.
