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
