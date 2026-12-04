# The way back (AWS → Salesforce), created only when the M4 variables are set.
#
# The Lambda publishes OrderCreated on the orders bus. A rule sends the event's detail (which is
# already the Order_Created__e body, see contracts/order-created.schema.json) to an API destination:
# a POST on /services/data/vXX.X/sobjects/Order_Created__e, authenticated with OAuth client
# credentials of the External Client App. Its run-as user can only publish that event.
#
# Guardrail 3: the consumer secret never passes through Terraform, git or CI. Terraform creates the
# connection with a placeholder and ignores its auth parameters from then on; the consultant types
# the real secret once in the EventBridge console. AWS keeps it in Secrets Manager.

locals {
  return_enabled = var.salesforce_my_domain_url != "" && var.salesforce_client_id != ""
}

resource "aws_cloudwatch_event_connection" "salesforce" {
  count              = local.return_enabled ? 1 : 0
  name               = "salesforce"
  description        = "OAuth client credentials of the External Client App. The secret is typed in the console, never in Terraform."
  authorization_type = "OAUTH_CLIENT_CREDENTIALS"

  auth_parameters {
    oauth {
      authorization_endpoint = "${var.salesforce_my_domain_url}/services/oauth2/token"
      http_method            = "POST"

      client_parameters {
        client_id     = var.salesforce_client_id
        client_secret = "typed-in-the-eventbridge-console"
      }

      oauth_http_parameters {
        body {
          key             = "grant_type"
          value           = "client_credentials"
          is_value_secret = false
        }
      }
    }
  }

  lifecycle {
    ignore_changes = [auth_parameters]
  }
}

resource "aws_cloudwatch_event_api_destination" "order_created" {
  count                            = local.return_enabled ? 1 : 0
  name                             = "salesforce-order-created"
  description                      = "Publishes Order_Created__e in Salesforce."
  invocation_endpoint              = "${var.salesforce_my_domain_url}/services/data/v${var.salesforce_api_version}/sobjects/Order_Created__e"
  http_method                      = "POST"
  invocation_rate_limit_per_second = 10
  connection_arn                   = aws_cloudwatch_event_connection.salesforce[0].arn
}

data "aws_iam_policy_document" "events_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "invoke_salesforce" {
  count              = local.return_enabled ? 1 : 0
  name               = "eventbridge-invoke-salesforce"
  assume_role_policy = data.aws_iam_policy_document.events_trust.json
}

# Guardrail 2: EventBridge may call this one API destination, nothing else.
data "aws_iam_policy_document" "invoke_salesforce" {
  count = local.return_enabled ? 1 : 0
  statement {
    sid       = "InvokeOneApiDestination"
    actions   = ["events:InvokeApiDestination"]
    resources = [aws_cloudwatch_event_api_destination.order_created[0].arn]
  }
}

resource "aws_iam_role_policy" "invoke_salesforce" {
  count  = local.return_enabled ? 1 : 0
  name   = "invoke-salesforce-order-created"
  role   = aws_iam_role.invoke_salesforce[0].id
  policy = data.aws_iam_policy_document.invoke_salesforce[0].json
}

resource "aws_cloudwatch_event_rule" "order_created" {
  count          = local.return_enabled ? 1 : 0
  name           = "order-created-to-salesforce"
  description    = "The ERP's answer goes back to Salesforce as Order_Created__e."
  event_bus_name = aws_cloudwatch_event_bus.orders.name
  event_pattern = jsonencode({
    source        = ["csllabs.erp"]
    "detail-type" = ["OrderCreated"]
  })
}

resource "aws_cloudwatch_event_target" "order_created_salesforce" {
  count          = local.return_enabled ? 1 : 0
  rule           = aws_cloudwatch_event_rule.order_created[0].name
  event_bus_name = aws_cloudwatch_event_bus.orders.name
  target_id      = "salesforce"
  arn            = aws_cloudwatch_event_api_destination.order_created[0].arn
  role_arn       = aws_iam_role.invoke_salesforce[0].arn
  input_path     = "$.detail"

  retry_policy {
    maximum_event_age_in_seconds = 86400 # a day: Salesforce maintenance windows are covered
    maximum_retry_attempts       = 185
  }

  # Guardrail 4: an answer Salesforce did not accept is kept, with an alarm.
  dead_letter_config {
    arn = aws_sqs_queue.order_answer_dlq[0].arn
  }
}

resource "aws_sqs_queue" "order_answer_dlq" {
  count                     = local.return_enabled ? 1 : 0
  name                      = "order-answer-dlq"
  message_retention_seconds = 1209600
  sqs_managed_sse_enabled   = true
}

data "aws_iam_policy_document" "answer_dlq" {
  count = local.return_enabled ? 1 : 0
  statement {
    sid       = "AnswerRuleOnly"
    actions   = ["sqs:SendMessage"]
    resources = [aws_sqs_queue.order_answer_dlq[0].arn]
    principals {
      type        = "Service"
      identifiers = ["events.amazonaws.com"]
    }
    condition {
      test     = "ArnEquals"
      variable = "aws:SourceArn"
      values   = [aws_cloudwatch_event_rule.order_created[0].arn]
    }
  }
}

resource "aws_sqs_queue_policy" "order_answer_dlq" {
  count     = local.return_enabled ? 1 : 0
  queue_url = aws_sqs_queue.order_answer_dlq[0].id
  policy    = data.aws_iam_policy_document.answer_dlq[0].json
}

resource "aws_cloudwatch_metric_alarm" "answer_dlq_not_empty" {
  count               = local.return_enabled ? 1 : 0
  alarm_name          = "order-answer-dlq-not-empty"
  alarm_description   = "Salesforce did not accept an Order_Created__e (expired secret, missing permission, wrong field). Check the EventBridge connection, then replay from order-answer-dlq."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.order_answer_dlq[0].name }
  statistic           = "Maximum"
  period              = 60
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [aws_sns_topic.alerts.arn]
  ok_actions          = [aws_sns_topic.alerts.arn]
}
