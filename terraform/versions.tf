terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.70"
    }
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }

  # State lives in a bucket this stack does not create, so destroy cannot
  # delete the state out from under itself. CI uses -backend=false.
  backend "s3" {}
}
