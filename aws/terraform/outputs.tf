output "sandbox_event_bus" {
  description = "Send manual test events here: aws events put-events --entries file://aws/events/opportunity-won.sample.json"
  value       = aws_cloudwatch_event_bus.sandbox.name
}

output "orders_event_bus_arn" {
  value = aws_cloudwatch_event_bus.orders.arn
}

output "queue_url" {
  value = aws_sqs_queue.create_order.url
}

output "dead_letter_queue_url" {
  value = aws_sqs_queue.create_order_dlq.url
}

output "orders_table" {
  value = aws_dynamodb_table.orders.name
}

output "lambda_function" {
  value = aws_lambda_function.create_order.function_name
}

output "salesforce_connection" {
  description = "Type the External Client App's consumer secret here, in the EventBridge console (Integration → Connections)."
  value       = local.return_enabled ? aws_cloudwatch_event_connection.salesforce[0].name : "not created yet (set the M4 variables)"
}

output "salesforce_partner_bus" {
  value = var.salesforce_event_source_name == "" ? "not associated yet (set salesforce_event_source_name)" : aws_cloudwatch_event_bus.salesforce[0].name
}
