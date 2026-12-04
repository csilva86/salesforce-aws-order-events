# The pipeline's way into AWS (M5, guardrail 3): GitHub Actions gets short-lived credentials
# through OpenID Connect. No access key exists anywhere.
#
# Two roles, each usable only by this repository:
# - github-plan:  pull requests. Read only: it can refresh the state and show a plan, never change.
# - github-apply: the "production" GitHub environment, which needs the consultant's approval.
#                 It can change only this project's resources, named one by one.

variable "github_repository" {
  description = "owner/name of the repository whose workflows may assume the roles."
  type        = string
  default     = "csilva86/salesforce-aws-order-events"
}

locals {
  account = data.aws_caller_identity.current.account_id
  region  = "us-east-1"
  oidc    = "token.actions.githubusercontent.com"
}

resource "aws_iam_openid_connect_provider" "github" {
  url            = "https://${local.oidc}"
  client_id_list = ["sts.amazonaws.com"]
}

data "aws_iam_policy_document" "trust_plan" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc}:sub"
      values   = ["repo:${var.github_repository}:pull_request"]
    }
  }
}

data "aws_iam_policy_document" "trust_apply" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [aws_iam_openid_connect_provider.github.arn]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc}:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "${local.oidc}:sub"
      values   = ["repo:${var.github_repository}:environment:production"]
    }
  }
}

# What `terraform plan` needs to read: the state, and the current settings of each resource type.
# Describe/Get/List only. Secret values are not readable (no GetSecretValue anywhere).
data "aws_iam_policy_document" "read_for_plan" {
  #checkov:skip=CKV_AWS_356:Describe/Get/List only, for terraform refresh across resource types; secret values are not readable. tests/test_terraform.py enforces read-only actions on "*".
  statement {
    sid = "ReadOnlyDescribe"
    actions = [
      "events:DescribeEventBus", "events:DescribeRule", "events:DescribeConnection",
      "events:DescribeApiDestination", "events:DescribeEventSource", "events:ListTargetsByRule",
      "events:ListTagsForResource",
      "sqs:GetQueueAttributes", "sqs:GetQueueUrl", "sqs:ListQueueTags",
      "lambda:GetFunction", "lambda:GetFunctionCodeSigningConfig", "lambda:GetEventSourceMapping",
      "lambda:ListVersionsByFunction", "lambda:ListTags", "lambda:GetPolicy",
      "lambda:GetFunctionConcurrency", "lambda:GetRuntimeManagementConfig",
      "dynamodb:DescribeTable", "dynamodb:DescribeContinuousBackups", "dynamodb:DescribeTimeToLive",
      "dynamodb:ListTagsOfResource",
      "logs:DescribeLogGroups", "logs:ListTagsForResource", "logs:ListTagsLogGroup",
      "sns:GetTopicAttributes", "sns:GetSubscriptionAttributes", "sns:ListTagsForResource",
      "sns:ListSubscriptionsByTopic",
      "cloudwatch:DescribeAlarms", "cloudwatch:ListTagsForResource",
      "iam:GetRole", "iam:GetRolePolicy", "iam:ListRolePolicies", "iam:ListAttachedRolePolicies",
      "iam:ListRoleTags", "iam:ListInstanceProfilesForRole",
      "sts:GetCallerIdentity",
    ]
    resources = ["*"]
  }
  statement {
    sid       = "ReadState"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "ReadStateObjects"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.state.arn}/*"]
  }
}

# What `terraform apply` may change: this project's resources, named one by one (guardrail 2).
data "aws_iam_policy_document" "manage_project" {
  #checkov:skip=CKV_AWS_356:The only "*" is lambda:CreateEventSourceMapping, which cannot name a resource; a condition limits it to our function.
  statement {
    sid     = "WriteStateAndLock"
    actions = ["s3:PutObject", "s3:DeleteObject"]
    resources = [
      "${aws_s3_bucket.state.arn}/salesforce-aws-order-events/terraform.tfstate",
      "${aws_s3_bucket.state.arn}/salesforce-aws-order-events/terraform.tfstate.tflock",
    ]
  }
  statement {
    sid     = "EventBridge"
    actions = ["events:*"]
    resources = [
      "arn:aws:events:${local.region}:${local.account}:event-bus/order-events-sandbox",
      "arn:aws:events:${local.region}:${local.account}:event-bus/orders",
      "arn:aws:events:${local.region}:${local.account}:event-bus/aws.partner/salesforce.com/*",
      "arn:aws:events:${local.region}:${local.account}:rule/order-events-sandbox/*",
      "arn:aws:events:${local.region}:${local.account}:rule/orders/*",
      "arn:aws:events:${local.region}:${local.account}:rule/aws.partner/salesforce.com/*",
      "arn:aws:events:${local.region}:${local.account}:connection/salesforce/*",
      "arn:aws:events:${local.region}:${local.account}:api-destination/salesforce-order-created/*",
      "arn:aws:events:${local.region}::event-source/aws.partner/salesforce.com/*",
    ]
  }
  statement {
    sid     = "Queues"
    actions = ["sqs:*"]
    resources = [
      "arn:aws:sqs:${local.region}:${local.account}:create-order",
      "arn:aws:sqs:${local.region}:${local.account}:create-order-dlq",
      "arn:aws:sqs:${local.region}:${local.account}:order-answer-dlq",
    ]
  }
  statement {
    sid     = "Lambda"
    actions = ["lambda:*"]
    resources = [
      "arn:aws:lambda:${local.region}:${local.account}:function:create-order",
      "arn:aws:lambda:${local.region}:${local.account}:event-source-mapping:*",
    ]
  }
  # CreateEventSourceMapping cannot name a resource: the condition limits it to our function.
  statement {
    sid       = "MapOurQueueToOurFunction"
    actions   = ["lambda:CreateEventSourceMapping"]
    resources = ["*"]
    condition {
      test     = "ArnEquals"
      variable = "lambda:FunctionArn"
      values   = ["arn:aws:lambda:${local.region}:${local.account}:function:create-order"]
    }
  }
  statement {
    sid       = "Table"
    actions   = ["dynamodb:*"]
    resources = ["arn:aws:dynamodb:${local.region}:${local.account}:table/orders"]
  }
  statement {
    sid     = "Logs"
    actions = ["logs:*"]
    resources = [
      "arn:aws:logs:${local.region}:${local.account}:log-group:/aws/lambda/create-order",
      "arn:aws:logs:${local.region}:${local.account}:log-group:/aws/lambda/create-order:*",
    ]
  }
  statement {
    sid       = "Alerts"
    actions   = ["sns:*"]
    resources = ["arn:aws:sns:${local.region}:${local.account}:order-events-alerts"]
  }
  statement {
    sid     = "Alarms"
    actions = ["cloudwatch:*"]
    resources = [
      "arn:aws:cloudwatch:${local.region}:${local.account}:alarm:create-order-*",
      "arn:aws:cloudwatch:${local.region}:${local.account}:alarm:order-answer-dlq-not-empty",
    ]
  }
  statement {
    sid = "ProjectRoles"
    actions = [
      "iam:CreateRole", "iam:DeleteRole", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
      "iam:TagRole", "iam:UntagRole", "iam:PutRolePolicy", "iam:DeleteRolePolicy",
    ]
    resources = [
      "arn:aws:iam::${local.account}:role/create-order-lambda",
      "arn:aws:iam::${local.account}:role/eventbridge-invoke-salesforce",
    ]
  }
  statement {
    sid     = "PassProjectRolesToTheirService"
    actions = ["iam:PassRole"]
    resources = [
      "arn:aws:iam::${local.account}:role/create-order-lambda",
      "arn:aws:iam::${local.account}:role/eventbridge-invoke-salesforce",
    ]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com", "events.amazonaws.com"]
    }
  }
  # EventBridge keeps the connection's credentials in Secrets Manager. The pipeline may create and
  # update that secret's metadata, but never read its value.
  statement {
    sid = "ConnectionSecretWithoutReading"
    actions = [
      "secretsmanager:CreateSecret", "secretsmanager:UpdateSecret", "secretsmanager:PutSecretValue",
      "secretsmanager:DeleteSecret", "secretsmanager:DescribeSecret", "secretsmanager:TagResource",
    ]
    resources = ["arn:aws:secretsmanager:${local.region}:${local.account}:secret:events!connection/salesforce/*"]
  }
}

resource "aws_iam_role" "github_plan" {
  name                 = "github-plan"
  description          = "GitHub Actions, pull requests of ${var.github_repository}: read only, for terraform plan."
  assume_role_policy   = data.aws_iam_policy_document.trust_plan.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "github_plan_read" {
  name   = "read-for-plan"
  role   = aws_iam_role.github_plan.id
  policy = data.aws_iam_policy_document.read_for_plan.json
}

resource "aws_iam_role" "github_apply" {
  name                 = "github-apply"
  description          = "GitHub Actions, production environment of ${var.github_repository} (approved by the consultant): terraform apply."
  assume_role_policy   = data.aws_iam_policy_document.trust_apply.json
  max_session_duration = 3600
}

resource "aws_iam_role_policy" "github_apply_read" {
  name   = "read-for-plan"
  role   = aws_iam_role.github_apply.id
  policy = data.aws_iam_policy_document.read_for_plan.json
}

resource "aws_iam_role_policy" "github_apply_manage" {
  name   = "manage-project-resources"
  role   = aws_iam_role.github_apply.id
  policy = data.aws_iam_policy_document.manage_project.json
}

output "github_plan_role_arn" {
  description = "GitHub → Settings → Secrets and variables → Actions → Variables: AWS_PLAN_ROLE_ARN"
  value       = aws_iam_role.github_plan.arn
}

output "github_apply_role_arn" {
  description = "GitHub → Settings → Secrets and variables → Actions → Variables: AWS_APPLY_ROLE_ARN"
  value       = aws_iam_role.github_apply.arn
}
