variable "region" {
  description = "AWS region for everything."
  type        = string
  default     = "us-east-1"
}

variable "project" {
  description = "Name used in tags and as a prefix."
  type        = string
  default     = "salesforce-aws-order-events"
}

variable "alert_email" {
  description = "E-mail that receives the alarms (dead-letter queue, Lambda errors). Set it in terraform.tfvars, which is git-ignored."
  type        = string
}

variable "salesforce_event_source_name" {
  description = "Partner event source created by Event Relay (M4), for example aws.partner/salesforce.com/00D.../0YL.... Empty until then: only the sandbox bus feeds the queue."
  type        = string
  default     = ""
}

variable "log_retention_days" {
  description = "How long Lambda logs are kept. Short on purpose: logs cost money and hold no business data."
  type        = number
  default     = 14
}
