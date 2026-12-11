# Which Terraform and which AWS plugin (provider) this setup needs, so every machine behaves the same.
terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0" # any 6.x; .terraform.lock.hcl pins the exact one
    }
  }
}

# The connection to AWS. No endpoint is set here: AWS_ENDPOINT_URL in your shell sends calls to moto,
# and without it they go to the real AWS.
provider "aws" {
  region = var.region

  # Put these tags on everything, so you can find (and check you deleted) what this project made.
  default_tags {
    tags = {
      Project   = var.project
      ManagedBy = "terraform"
    }
  }
}
