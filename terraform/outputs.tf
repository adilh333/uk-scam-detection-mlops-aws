output "artifact_bucket" {
  description = "Bucket for model artifacts, evaluation reports, and baselines."
  value       = aws_s3_bucket.artifacts.bucket
}

output "data_bucket" {
  description = "Bucket for generated payment extracts."
  value       = aws_s3_bucket.data.bucket
}

output "monitor_bucket" {
  description = "Bucket for request capture and monitoring reports."
  value       = aws_s3_bucket.monitor.bucket
}

output "sagemaker_role_arn" {
  description = "Execution role the training pipeline and the endpoint assume."
  value       = aws_iam_role.sagemaker.arn
}

output "model_package_group" {
  description = "Model Registry group name."
  value       = aws_sagemaker_model_package_group.this.model_package_group_name
}

output "training_pipeline_name" {
  description = "Pipeline name passed to the upsert script and to EventBridge."
  value       = var.training_pipeline_name
}

output "score_api_url" {
  description = "POST /score on this URL. GET /health checks the Lambda only."
  value       = "${aws_apigatewayv2_stage.prod.invoke_url}/score"
}

output "deploy_role_arn" {
  description = "GitHub OIDC role. Empty until the OIDC provider is configured."
  value       = try(aws_iam_role.deploy[0].arn, "")
}

output "endpoint_name" {
  description = "Endpoint name. The endpoint itself exists only after enable_endpoint is applied."
  value       = var.endpoint_name
}
