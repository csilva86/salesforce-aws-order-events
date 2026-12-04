# The queue between EventBridge and the Lambda (guardrail 4): it absorbs peaks and retries
# failures. After 3 failed attempts a message moves to the dead-letter queue, which raises an alarm.

resource "aws_sqs_queue" "create_order_dlq" {
  name                      = "create-order-dlq"
  message_retention_seconds = 1209600 # 14 days: time to look, fix and replay
  sqs_managed_sse_enabled   = true
}

resource "aws_sqs_queue" "create_order" {
  name                       = "create-order"
  visibility_timeout_seconds = 180    # 6 × the Lambda timeout, as AWS recommends
  message_retention_seconds  = 345600 # 4 days
  sqs_managed_sse_enabled    = true

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.create_order_dlq.arn
    maxReceiveCount     = 3
  })
}

# Only our EventBridge rules may send messages to the queues.
data "aws_iam_policy_document" "eventbridge_to_queue" {
  for_each = {
    main = aws_sqs_queue.create_order.arn
    dlq  = aws_sqs_queue.create_order_dlq.arn
  }

  statement {
    sid       = "EventBridgeRulesOnly"
    effect    = "Allow"
    actions   = ["sqs:SendMessage"]
    resources = [each.value]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [for rule in aws_cloudwatch_event_rule.opportunity_won : rule.arn]
    }
  }
}

resource "aws_sqs_queue_policy" "create_order" {
  queue_url = aws_sqs_queue.create_order.id
  policy    = data.aws_iam_policy_document.eventbridge_to_queue["main"].json
}

resource "aws_sqs_queue_policy" "create_order_dlq" {
  queue_url = aws_sqs_queue.create_order_dlq.id
  policy    = data.aws_iam_policy_document.eventbridge_to_queue["dlq"].json
}
