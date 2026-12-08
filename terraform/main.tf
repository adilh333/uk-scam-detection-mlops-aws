provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project     = var.name_prefix
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}

data "aws_caller_identity" "current" {}

locals {
  account_id    = data.aws_caller_identity.current.account_id
  bucket_prefix = "${var.name_prefix}-${local.account_id}"
  training_pipeline_arn = format(
    "arn:aws:sagemaker:%s:%s:pipeline/%s",
    var.region,
    local.account_id,
    var.training_pipeline_name,
  )
  endpoint_arn = format(
    "arn:aws:sagemaker:%s:%s:endpoint/%s",
    var.region,
    local.account_id,
    var.endpoint_name,
  )
  create_deploy_role = var.create_github_oidc_provider || var.github_oidc_provider_arn != ""
  github_oidc_arn    = var.create_github_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn : var.github_oidc_provider_arn
}
