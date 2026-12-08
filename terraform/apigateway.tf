resource "aws_apigatewayv2_api" "score" {
  name          = "${var.name_prefix}-score"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "score" {
  api_id                 = aws_apigatewayv2_api.score.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.score.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "score" {
  api_id    = aws_apigatewayv2_api.score.id
  route_key = "POST /score"
  target    = "integrations/${aws_apigatewayv2_integration.score.id}"
}

resource "aws_apigatewayv2_route" "health" {
  api_id    = aws_apigatewayv2_api.score.id
  route_key = "GET /health"
  target    = "integrations/${aws_apigatewayv2_integration.score.id}"
}

resource "aws_apigatewayv2_stage" "prod" {
  api_id      = aws_apigatewayv2_api.score.id
  name        = "prod"
  auto_deploy = true
}

resource "aws_lambda_permission" "score" {
  statement_id  = "AllowApiGateway"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.score.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.score.execution_arn}/*/*"
}
