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

variable "salesforce_my_domain_url" {
  description = "My Domain URL of the org, for example https://myorg-dev-ed.develop.my.salesforce.com. Empty until M4: then the way back is not created."
  type        = string
  default     = ""

  validation {
    condition     = var.salesforce_my_domain_url == "" || can(regex("^https://[A-Za-z0-9.-]+\\.my\\.salesforce\\.com$", var.salesforce_my_domain_url))
    error_message = "Use the My Domain URL, like https://myorg-dev-ed.develop.my.salesforce.com, without a trailing slash."
  }
}

variable "salesforce_client_id" {
  description = "Consumer key of the External Client App (not a secret, but org-specific: keep it in terraform.tfvars). The consumer secret is never given to Terraform: it is typed once in the EventBridge console."
  type        = string
  default     = ""
}

variable "salesforce_api_version" {
  description = "Salesforce REST API version used to publish Order_Created__e."
  type        = string
  default     = "65.0"
}
