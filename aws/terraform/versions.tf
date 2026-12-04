terraform {
  required_version = ">= 1.10"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }

  # Bucket and key come from backend.hcl (git-ignored, see backend.example.hcl):
  #   terraform init -backend-config=backend.hcl
  backend "s3" {}
}
