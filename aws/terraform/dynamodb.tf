# The "ERP": one item per order (pk = OPP#<opportunity id>) and one counter per year
# (pk = COUNTER#<year>). On demand: it costs nothing while idle (guardrail 1).
# Point-in-time recovery is off on purpose: it has a monthly price and the data is a demo.
# Encryption at rest uses DynamoDB's default AWS-owned key, which is free.

resource "aws_dynamodb_table" "orders" {
  name         = "orders"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "pk"

  attribute {
    name = "pk"
    type = "S"
  }
}
