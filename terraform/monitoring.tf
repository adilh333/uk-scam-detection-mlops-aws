resource "aws_cloudwatch_metric_alarm" "drift" {
  alarm_name          = "${var.name_prefix}-data-quality"
  alarm_description   = "Captured scoring features violated the training baseline. EventBridge starts a retraining pipeline execution."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "DataQualityViolations"
  namespace           = var.metric_namespace
  period              = 86400
  statistic           = "Maximum"
  threshold           = 0
  treat_missing_data  = "notBreaching"
}

resource "aws_cloudwatch_metric_alarm" "endpoint_errors" {
  alarm_name          = "${var.name_prefix}-endpoint-errors"
  alarm_description   = "SageMaker endpoint 5XX responses. Stays quiet until the endpoint exists and is called."
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 1
  metric_name         = "Invocation5XXErrors"
  namespace           = "AWS/SageMaker"
  period              = 300
  statistic           = "Sum"
  threshold           = 0
  treat_missing_data  = "notBreaching"

  dimensions = {
    EndpointName = var.endpoint_name
    VariantName  = "AllTraffic"
  }
}

resource "aws_cloudwatch_dashboard" "this" {
  dashboard_name = var.name_prefix
  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          title  = "Data-quality violations"
          region = var.region
          view   = "timeSeries"
          stat   = "Maximum"
          period = 86400
          metrics = [
            [var.metric_namespace, "DataQualityViolations"],
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6
        properties = {
          title  = "Endpoint invocations and latency"
          region = var.region
          view   = "timeSeries"
          period = 300
          metrics = [
            ["AWS/SageMaker", "Invocations", "EndpointName", var.endpoint_name, "VariantName", "AllTraffic"],
            [".", "ModelLatency", ".", ".", ".", "."],
            [".", "OverheadLatency", ".", ".", ".", "."],
          ]
        }
      },
      {
        type   = "alarm"
        x      = 0
        y      = 6
        width  = 24
        height = 4
        properties = {
          title  = "Alarms"
          region = var.region
          alarms = [
            aws_cloudwatch_metric_alarm.drift.arn,
            aws_cloudwatch_metric_alarm.endpoint_errors.arn,
          ]
        }
      },
    ]
  })
}

resource "aws_cloudwatch_event_rule" "monthly" {
  name                = "${var.name_prefix}-monthly-retrain"
  description         = "Start the training pipeline on the first day of the month."
  schedule_expression = "cron(0 6 1 * ? *)"
}

resource "aws_cloudwatch_event_target" "monthly" {
  rule      = aws_cloudwatch_event_rule.monthly.name
  target_id = "training-pipeline"
  arn       = local.training_pipeline_arn
  role_arn  = aws_iam_role.events.arn

  sagemaker_pipeline_target {
    pipeline_parameter_list {
      name  = "Trigger"
      value = "schedule"
    }
  }
}

resource "aws_cloudwatch_event_rule" "drift" {
  name        = "${var.name_prefix}-drift-retrain"
  description = "Start the training pipeline when the data-quality alarm fires."
  event_pattern = jsonencode({
    source      = ["aws.cloudwatch"]
    detail-type = ["CloudWatch Alarm State Change"]
    detail = {
      alarmName = [aws_cloudwatch_metric_alarm.drift.alarm_name]
      state = {
        value = ["ALARM"]
      }
    }
  })
}

resource "aws_cloudwatch_event_target" "drift" {
  rule      = aws_cloudwatch_event_rule.drift.name
  target_id = "training-pipeline"
  arn       = local.training_pipeline_arn
  role_arn  = aws_iam_role.events.arn

  sagemaker_pipeline_target {
    pipeline_parameter_list {
      name  = "Trigger"
      value = "drift"
    }
  }
}

resource "aws_cloudwatch_event_rule" "drift_check" {
  name                = "${var.name_prefix}-drift-check"
  description         = "Compare yesterday's captured scores with the baseline."
  schedule_expression = "rate(1 day)"
}

resource "aws_cloudwatch_event_target" "drift_check" {
  rule      = aws_cloudwatch_event_rule.drift_check.name
  target_id = "drift-lambda"
  arn       = aws_lambda_function.drift.arn
}

resource "aws_lambda_permission" "drift_check" {
  statement_id  = "AllowEventBridge"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.drift.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.drift_check.arn
}
