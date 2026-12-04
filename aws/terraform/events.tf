# Event buses and the rule that feeds the queue.
#
# Inbound (Salesforce → AWS):
# - order-events-sandbox: a bus of our own for manual tests and drills (M3, M6). Only this account
#   can put events on it.
# - the Salesforce partner bus, created from the Event Relay event source once it exists (M4).
# Both send Opportunity_Won__e to the same queue.
#
# Outbound (AWS → Salesforce):
# - orders: the Lambda publishes OrderCreated here; M4 adds the rule to the API destination.

resource "aws_cloudwatch_event_bus" "sandbox" {
  name = "order-events-sandbox"
}

resource "aws_cloudwatch_event_bus" "salesforce" {
  count             = var.salesforce_event_source_name == "" ? 0 : 1
  name              = var.salesforce_event_source_name
  event_source_name = var.salesforce_event_source_name
}

resource "aws_cloudwatch_event_bus" "orders" {
  name = "orders"
}

locals {
  inbound_buses = merge(
    { sandbox = aws_cloudwatch_event_bus.sandbox.name },
    var.salesforce_event_source_name == "" ? {} : { salesforce = aws_cloudwatch_event_bus.salesforce[0].name },
  )
}

resource "aws_cloudwatch_event_rule" "opportunity_won" {
  for_each       = local.inbound_buses
  name           = "opportunity-won-to-queue"
  description    = "Opportunity_Won__e from Salesforce goes to the create-order queue."
  event_bus_name = each.value
  event_pattern = jsonencode({
    "detail-type" = ["Opportunity_Won__e"]
  })
}

resource "aws_cloudwatch_event_target" "opportunity_won_queue" {
  for_each       = local.inbound_buses
  rule           = aws_cloudwatch_event_rule.opportunity_won[each.key].name
  event_bus_name = each.value
  target_id      = "create-order-queue"
  arn            = aws_sqs_queue.create_order.arn

  retry_policy {
    maximum_event_age_in_seconds = 3600
    maximum_retry_attempts       = 10
  }

  # If EventBridge cannot deliver to the queue, the event is kept in the dead-letter queue.
  dead_letter_config {
    arn = aws_sqs_queue.create_order_dlq.arn
  }
}
