variable "region" {
  description = "AWS region. London is the default for a UK payments workload."
  type        = string
  default     = "eu-west-2"
}

variable "name_prefix" {
  description = "Short lowercase prefix for resource names."
  type        = string
  default     = "uk-app-scam"

  validation {
    condition     = can(regex("^[a-z][a-z0-9-]{2,24}$", var.name_prefix))
    error_message = "name_prefix must be 3-25 characters, lowercase, starting with a letter."
  }
}

variable "environment" {
  description = "Tag value, for example demo or prod."
  type        = string
  default     = "demo"
}

variable "force_destroy_buckets" {
  description = "Allow terraform destroy to delete non-empty project buckets. The state bucket is not managed here. Turn this off if the buckets hold anything you need to keep."
  type        = bool
  default     = true
}

variable "model_package_group_name" {
  description = "SageMaker Model Registry group the pipeline registers into."
  type        = string
  default     = "uk-app-scam"
}

variable "training_pipeline_name" {
  description = "Name of the SageMaker pipeline created by scripts/upsert_pipeline.py."
  type        = string
  default     = "uk-app-scam-training"
}

variable "endpoint_name" {
  description = "SageMaker endpoint name. Created only when enable_endpoint is true."
  type        = string
  default     = "uk-app-scam"
}

variable "enable_endpoint" {
  description = "Create the inference endpoint. Requires model_data_url from an approved model package."
  type        = bool
  default     = false
}

variable "model_data_url" {
  description = "s3:// URI of model.tar.gz to serve. Leave empty until the first model is approved."
  type        = string
  default     = ""
}

variable "inference_mode" {
  description = "serverless (default, no idle cost) or realtime (required for native Model Monitor data capture)."
  type        = string
  default     = "serverless"

  validation {
    condition     = contains(["serverless", "realtime"], var.inference_mode)
    error_message = "inference_mode must be serverless or realtime."
  }
}

variable "serverless_memory_mb" {
  description = "Serverless endpoint memory. 2048 is enough for this LightGBM bundle."
  type        = number
  default     = 2048

  validation {
    condition     = contains([1024, 2048, 3072, 4096, 5120, 6144], var.serverless_memory_mb)
    error_message = "serverless_memory_mb must be one of 1024, 2048, 3072, 4096, 5120, 6144."
  }
}

variable "serverless_max_concurrency" {
  description = "Cap on concurrent serverless invocations. Kept low so a demo cannot fan out."
  type        = number
  default     = 2

  validation {
    condition     = var.serverless_max_concurrency >= 1 && var.serverless_max_concurrency <= 20
    error_message = "serverless_max_concurrency must be between 1 and 20."
  }
}

variable "realtime_instance_type" {
  description = "Instance type used only when inference_mode is realtime."
  type        = string
  default     = "ml.m5.large"
}

variable "enable_native_model_monitor" {
  description = "Attach a SageMaker Model Monitor data-quality schedule. Requires a realtime endpoint. New AWS accounts cannot use Model Monitor, and serverless endpoints cannot either."
  type        = bool
  default     = false
}

variable "capture_sampling_percentage" {
  description = "Data capture sample rate on a realtime endpoint. Ignored for serverless."
  type        = number
  default     = 100
}

variable "sklearn_image_uri" {
  description = "SageMaker sklearn image in eu-west-2, as resolved by the SageMaker Python SDK."
  type        = string
  default     = "764974769150.dkr.ecr.eu-west-2.amazonaws.com/sagemaker-scikit-learn:1.4-2-cpu-py3"
}

variable "model_monitor_image_uri" {
  description = "Model Monitor analyzer image in eu-west-2. Used only when native monitoring is enabled."
  type        = string
  default     = "749857270468.dkr.ecr.eu-west-2.amazonaws.com/sagemaker-model-monitor-analyzer:latest"
}

variable "scoring_api_key" {
  description = "Optional shared secret the score Lambda expects in the x-api-key header. Empty disables the check. Stored in Terraform state if set."
  type        = string
  default     = ""
  sensitive   = true
}

variable "metric_namespace" {
  description = "CloudWatch namespace the drift Lambda writes to."
  type        = string
  default     = "UkAppScam/Monitoring"
}

variable "github_repository" {
  description = "GitHub repository allowed to assume the deploy role, as owner/name."
  type        = string
  default     = "adilh333/uk-scam-detection-mlops-aws"
}

variable "github_environment" {
  description = "GitHub environment name on the deploy workflow."
  type        = string
  default     = "production"
}

variable "create_github_oidc_provider" {
  description = "Create the account-wide GitHub OIDC provider. Leave false if the account already has one, and pass github_oidc_provider_arn instead."
  type        = bool
  default     = false
}

variable "github_oidc_provider_arn" {
  description = "Existing GitHub OIDC provider ARN. Used when create_github_oidc_provider is false."
  type        = string
  default     = ""
}

variable "terraform_state_bucket" {
  description = "Name of the pre-created Terraform state bucket. Required when the deploy role is created. Must match backend.hcl."
  type        = string
  default     = ""
}
