# Copy to backend.hcl (git-ignored) and put the bucket printed by aws/terraform/bootstrap.
bucket       = "order-events-tfstate-<account id>"
key          = "salesforce-aws-order-events/terraform.tfstate"
region       = "us-east-1"
encrypt      = true
use_lockfile = true
