data "archive_file" "score" {
  type        = "zip"
  output_path = "${path.module}/build/score.zip"

  source {
    content  = file("${path.module}/../src/mlops/api/handler.py")
    filename = "handler.py"
  }
  source {
    content  = "# package marker\n"
    filename = "mlops/__init__.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/inference/__init__.py")
    filename = "mlops/inference/__init__.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/inference/contract.py")
    filename = "mlops/inference/contract.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/monitoring/__init__.py")
    filename = "mlops/monitoring/__init__.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/monitoring/capture.py")
    filename = "mlops/monitoring/capture.py"
  }
}

data "archive_file" "drift" {
  type        = "zip"
  output_path = "${path.module}/build/drift.zip"

  source {
    content  = file("${path.module}/../src/mlops/api/drift_handler.py")
    filename = "handler.py"
  }
  source {
    content  = "# package marker\n"
    filename = "mlops/__init__.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/config.py")
    filename = "mlops/config.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/promotion.py")
    filename = "mlops/promotion.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/registry.py")
    filename = "mlops/registry.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/monitoring/__init__.py")
    filename = "mlops/monitoring/__init__.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/monitoring/capture.py")
    filename = "mlops/monitoring/capture.py"
  }
  source {
    content  = file("${path.module}/../src/mlops/monitoring/drift.py")
    filename = "mlops/monitoring/drift.py"
  }
}

resource "aws_cloudwatch_log_group" "score" {
  name              = "/aws/lambda/${var.name_prefix}-score"
  retention_in_days = 14
}

resource "aws_cloudwatch_log_group" "drift" {
  name              = "/aws/lambda/${var.name_prefix}-drift"
  retention_in_days = 14
}

resource "aws_lambda_function" "score" {
  function_name    = "${var.name_prefix}-score"
  role             = aws_iam_role.score.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.score.output_path
  source_code_hash = data.archive_file.score.output_base64sha256
  timeout          = 29
  memory_size      = 256

  environment {
    variables = {
      ENDPOINT_NAME   = var.endpoint_name
      CAPTURE_BUCKET  = aws_s3_bucket.monitor.bucket
      CAPTURE_PREFIX  = "capture"
      SCORING_API_KEY = var.scoring_api_key
    }
  }

  depends_on = [aws_cloudwatch_log_group.score, aws_iam_role_policy.score]
}

resource "aws_lambda_function" "drift" {
  function_name    = "${var.name_prefix}-drift"
  role             = aws_iam_role.drift.arn
  runtime          = "python3.12"
  handler          = "handler.handler"
  filename         = data.archive_file.drift.output_path
  source_code_hash = data.archive_file.drift.output_base64sha256
  timeout          = 120
  memory_size      = 256

  environment {
    variables = {
      MODEL_PACKAGE_GROUP = var.model_package_group_name
      ARTIFACT_BUCKET     = aws_s3_bucket.artifacts.bucket
      CAPTURE_BUCKET      = aws_s3_bucket.monitor.bucket
      CAPTURE_PREFIX      = "capture"
      BASELINE_PREFIX     = "baselines/latest"
      METRIC_NAMESPACE    = var.metric_namespace
    }
  }

  depends_on = [aws_cloudwatch_log_group.drift, aws_iam_role_policy.drift]
}
