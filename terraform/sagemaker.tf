resource "aws_sagemaker_model_package_group" "this" {
  model_package_group_name        = var.model_package_group_name
  model_package_group_description = "UK APP scam LightGBM versions. The pipeline registers PendingManualApproval only when the challenger beats the approved model."
}

resource "terraform_data" "endpoint_requires_model" {
  count = var.enable_endpoint && var.model_data_url == "" ? 1 : 0

  lifecycle {
    precondition {
      condition     = var.model_data_url != ""
      error_message = "enable_endpoint requires model_data_url, an s3 URI of model.tar.gz from an approved package."
    }
  }
}

resource "terraform_data" "monitor_requires_realtime" {
  count = var.enable_native_model_monitor && (var.inference_mode != "realtime" || !var.enable_endpoint) ? 1 : 0

  lifecycle {
    precondition {
      condition     = var.enable_endpoint && var.inference_mode == "realtime"
      error_message = "Native Model Monitor needs enable_endpoint and inference_mode=realtime. Serverless endpoints do not support data capture or Model Monitor, and Model Monitor is closed to new AWS accounts."
    }
  }
}

resource "aws_sagemaker_model" "this" {
  count              = var.enable_endpoint ? 1 : 0
  name               = "${var.name_prefix}-model"
  execution_role_arn = aws_iam_role.sagemaker.arn

  primary_container {
    image          = var.sklearn_image_uri
    model_data_url = var.model_data_url
    environment = {
      SAGEMAKER_PROGRAM = "inference_entry.py"
    }
  }
}

resource "aws_sagemaker_endpoint_configuration" "serverless" {
  count = var.enable_endpoint && var.inference_mode == "serverless" ? 1 : 0
  name  = "${var.name_prefix}-serverless"

  production_variants {
    variant_name = "AllTraffic"
    model_name   = aws_sagemaker_model.this[0].name

    serverless_config {
      max_concurrency   = var.serverless_max_concurrency
      memory_size_in_mb = var.serverless_memory_mb
    }
  }
}

resource "aws_sagemaker_endpoint_configuration" "realtime" {
  count = var.enable_endpoint && var.inference_mode == "realtime" ? 1 : 0
  name  = "${var.name_prefix}-realtime"

  production_variants {
    variant_name           = "AllTraffic"
    model_name             = aws_sagemaker_model.this[0].name
    instance_type          = var.realtime_instance_type
    initial_instance_count = 1
  }

  data_capture_config {
    initial_sampling_percentage = var.capture_sampling_percentage
    destination_s3_uri          = "s3://${aws_s3_bucket.monitor.bucket}/endpoint-capture"
    enable_capture              = true

    capture_options {
      capture_mode = "Input"
    }
    capture_options {
      capture_mode = "Output"
    }
    capture_content_type_header {
      json_content_types = ["application/json"]
    }
  }
}

resource "aws_sagemaker_endpoint" "this" {
  count = var.enable_endpoint ? 1 : 0
  name  = var.endpoint_name
  endpoint_config_name = (
    var.inference_mode == "serverless"
    ? aws_sagemaker_endpoint_configuration.serverless[0].name
    : aws_sagemaker_endpoint_configuration.realtime[0].name
  )
}

resource "aws_sagemaker_data_quality_job_definition" "this" {
  count = var.enable_native_model_monitor ? 1 : 0
  name  = "${var.name_prefix}-data-quality"

  data_quality_app_specification {
    image_uri = var.model_monitor_image_uri
  }

  data_quality_baseline_config {
    statistics_resource {
      s3_uri = "s3://${aws_s3_bucket.artifacts.bucket}/baselines/latest/statistics.json"
    }
    constraints_resource {
      s3_uri = "s3://${aws_s3_bucket.artifacts.bucket}/baselines/latest/constraints.json"
    }
  }

  data_quality_job_input {
    endpoint_input {
      endpoint_name = aws_sagemaker_endpoint.this[0].name
      local_path    = "/opt/ml/processing/input/endpoint"
    }
  }

  data_quality_job_output_config {
    monitoring_outputs {
      s3_output {
        s3_uri     = "s3://${aws_s3_bucket.monitor.bucket}/reports"
        local_path = "/opt/ml/processing/output"
      }
    }
  }

  job_resources {
    cluster_config {
      instance_count    = 1
      instance_type     = "ml.m5.large"
      volume_size_in_gb = 20
    }
  }

  role_arn = aws_iam_role.sagemaker.arn
}

resource "aws_sagemaker_monitoring_schedule" "data_quality" {
  count = var.enable_native_model_monitor ? 1 : 0
  name  = "${var.name_prefix}-data-quality"

  monitoring_schedule_config {
    monitoring_job_definition_name = aws_sagemaker_data_quality_job_definition.this[0].name
    monitoring_type                = "DataQuality"

    schedule_config {
      schedule_expression = "cron(0 7 * * ? *)"
    }
  }
}
