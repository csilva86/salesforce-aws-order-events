provider "aws" {
  region = var.region

  # Guardrail 1: every resource carries the project tags, so the bill can be read per project.
  default_tags {
    tags = {
      Project    = var.project
      ManagedBy  = "terraform"
      Repository = "github.com/csilva86/salesforce-aws-order-events"
    }
  }
}

data "aws_caller_identity" "current" {}
data "aws_region" "current" {}
