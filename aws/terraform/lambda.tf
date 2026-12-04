# The create_order Lambda (code in aws/lambda/create_order/src, no third-party dependencies).

data "archive_file" "create_order" {
  type        = "zip"
  source_dir  = "${path.module}/../lambda/create_order/src"
  output_path = "${path.module}/build/create_order.zip"
  excludes    = ["__pycache__"]
}

resource "aws_cloudwatch_log_group" "create_order" {
  name              = "/aws/lambda/create-order"
  retention_in_days = var.log_retention_days
}

data "aws_iam_policy_document" "lambda_trust" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "create_order" {
  name               = "create-order-lambda"
  assume_role_policy = data.aws_iam_policy_document.lambda_trust.json
}

# Guardrail 2: the Lambda reads its queue, writes its table, publishes on one bus. Nothing else.
data "aws_iam_policy_document" "create_order" {
  statement {
    sid       = "WriteOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.create_order.arn}:*"]
  }
  statement {
    sid = "ReadOwnQueue"
    actions = [
      "sqs:ReceiveMessage",
      "sqs:DeleteMessage",
      "sqs:GetQueueAttributes",
      "sqs:ChangeMessageVisibility",
    ]
    resources = [aws_sqs_queue.create_order.arn]
  }
  statement {
    sid       = "WriteOwnTable"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.orders.arn]
  }
  statement {
    sid       = "PublishAnswers"
    actions   = ["events:PutEvents"]
    resources = [aws_cloudwatch_event_bus.orders.arn]
  }
}

resource "aws_iam_role_policy" "create_order" {
  name   = "create-order-least-privilege"
  role   = aws_iam_role.create_order.id
  policy = data.aws_iam_policy_document.create_order.json
}

resource "aws_lambda_function" "create_order" {
  function_name    = "create-order"
  description      = "Opportunity_Won__e → order in DynamoDB → OrderCreated on the orders bus."
  role             = aws_iam_role.create_order.arn
  runtime          = "python3.13"
  architectures    = ["arm64"]
  handler          = "handler.lambda_handler"
  filename         = data.archive_file.create_order.output_path
  source_code_hash = data.archive_file.create_order.output_base64sha256
  memory_size      = 128
  timeout          = 30

  environment {
    variables = {
      TABLE_NAME     = aws_dynamodb_table.orders.name
      EVENT_BUS_NAME = aws_cloudwatch_event_bus.orders.name
    }
  }

  logging_config {
    log_format = "Text"
    log_group  = aws_cloudwatch_log_group.create_order.name
  }

  depends_on = [aws_iam_role_policy.create_order]
}

resource "aws_lambda_event_source_mapping" "create_order" {
  event_source_arn                   = aws_sqs_queue.create_order.arn
  function_name                      = aws_lambda_function.create_order.arn
  batch_size                         = 10
  maximum_batching_window_in_seconds = 1
  function_response_types            = ["ReportBatchItemFailures"]

  # At most 2 Lambdas at a time read the queue: enough for a demo, and a bug cannot fan out.
  scaling_config {
    maximum_concurrency = 2
  }
}
