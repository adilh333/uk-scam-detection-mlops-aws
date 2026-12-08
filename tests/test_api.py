import io
import json

import boto3
from botocore.stub import Stubber
from moto import mock_aws

from mlops.api import drift_handler
from mlops.api import handler as score_handler
from mlops.monitoring.capture import features_from_capture_line


def test_health_and_validation_do_not_call_sagemaker(monkeypatch):
    monkeypatch.delenv("SCORING_API_KEY", raising=False)
    health = score_handler.handler(
        {"rawPath": "/health", "requestContext": {"http": {"method": "GET"}}}
    )
    assert health["statusCode"] == 200
    assert json.loads(health["body"])["status"] == "ok"

    rejected = score_handler.handler(
        {
            "rawPath": "/score",
            "requestContext": {"http": {"method": "POST"}},
            "body": json.dumps({"amount_gbp": 10}),
        }
    )
    assert rejected["statusCode"] == 400
    fields = json.loads(rejected["body"])["fields"]
    assert "amount_gbp" not in fields
    assert "timestamp" in fields


def test_api_key_is_required_when_configured(monkeypatch):
    monkeypatch.setenv("SCORING_API_KEY", "secret")
    denied = score_handler.handler(
        {
            "rawPath": "/score",
            "requestContext": {"http": {"method": "POST"}},
            "headers": {},
            "body": "{}",
        }
    )
    assert denied["statusCode"] == 401


def test_score_invokes_the_endpoint_and_writes_a_capture_line(monkeypatch):
    from mlops.inference.contract import REQUIRED_FIELDS

    payload = {field: 0 for field in REQUIRED_FIELDS}
    payload["timestamp"] = "2025-01-01T00:00:00"
    payload["account_open_date"] = "2020-01-01"
    payload["cop_result"] = "match"
    payload["amount_gbp"] = 10

    response_body = json.dumps(
        {"score": 0.2, "decision": "allow", "features": {"log_amount": 2.3}, "reasons": []}
    )
    runtime = boto3.client("sagemaker-runtime", region_name="eu-west-2")
    stubber = Stubber(runtime)
    stubber.add_response(
        "invoke_endpoint",
        {"Body": io.BytesIO(response_body.encode()), "ContentType": "application/json"},
        {
            "EndpointName": "uk-app-scam",
            "ContentType": "application/json",
            "Accept": "application/json",
            "Body": json.dumps(payload).encode(),
        },
    )
    stubber.activate()
    monkeypatch.setenv("ENDPOINT_NAME", "uk-app-scam")
    monkeypatch.setenv("CAPTURE_BUCKET", "monitor")
    monkeypatch.setenv("CAPTURE_PREFIX", "capture")
    monkeypatch.delenv("SCORING_API_KEY", raising=False)

    with mock_aws():
        s3 = boto3.client("s3", region_name="eu-west-2")
        s3.create_bucket(
            Bucket="monitor",
            CreateBucketConfiguration={"LocationConstraint": "eu-west-2"},
        )

        original_client = boto3.client

        def client_router(service, **kwargs):
            if service == "sagemaker-runtime":
                return runtime
            return original_client(service, **kwargs)

        monkeypatch.setattr(score_handler.boto3, "client", client_router)
        result = score_handler.handler(
            {
                "rawPath": "/score",
                "requestContext": {"http": {"method": "POST"}},
                "body": json.dumps(payload),
            }
        )
        assert result["statusCode"] == 200
        assert json.loads(result["body"])["decision"] == "allow"
        listed = s3.list_objects_v2(Bucket="monitor", Prefix="capture/")
        assert listed["KeyCount"] == 1
        stored = s3.get_object(Bucket="monitor", Key=listed["Contents"][0]["Key"])["Body"].read().decode()
        assert features_from_capture_line(stored)["log_amount"] == 2.3
    stubber.assert_no_pending_responses()


def test_drift_handler_publishes_zero_without_a_baseline(monkeypatch):
    with mock_aws():
        monkeypatch.setenv("ARTIFACT_BUCKET", "missing-bucket")
        monkeypatch.setenv("CAPTURE_BUCKET", "missing-capture")
        monkeypatch.setenv("MODEL_PACKAGE_GROUP", "uk-app-scam")
        result = drift_handler.handler({})
        assert result["status"] == "no_baseline"
        assert result["violations"] == 0
        metrics = boto3.client("cloudwatch", region_name="eu-west-2").list_metrics(
            Namespace="UkAppScam/Monitoring"
        )
        assert metrics["Metrics"][0]["MetricName"] == "DataQualityViolations"
