"""API Gateway Lambda: validate, invoke the serverless endpoint, capture the pair.

The function is the ``handler`` export. Terraform zips this module together
with the small pure-Python helpers it imports. boto3 is provided by the Lambda
runtime.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime

import boto3
from botocore.exceptions import ClientError

from mlops.inference.contract import REQUIRED_FIELDS
from mlops.monitoring.capture import build_capture_record


def _response(status: int, payload: dict) -> dict:
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json"},
        "body": json.dumps(payload),
    }


def _api_key_ok(event: dict) -> bool:
    expected = os.environ.get("SCORING_API_KEY", "").strip()
    if not expected:
        return True
    headers = {str(key).lower(): value for key, value in (event.get("headers") or {}).items()}
    return headers.get("x-api-key") == expected


def _missing_fields(payload: dict) -> list[str]:
    return [field for field in REQUIRED_FIELDS if field not in payload]


def _write_capture(request_body: str, response_body: str) -> None:
    bucket = os.environ.get("CAPTURE_BUCKET", "").strip()
    if not bucket:
        return
    prefix = os.environ.get("CAPTURE_PREFIX", "capture").strip("/")
    now = datetime.now(UTC)
    event_id = uuid.uuid4().hex
    key = f"{prefix}/{now:%Y/%m/%d/%H}/{event_id}.jsonl"
    record = build_capture_record(
        request_body=request_body,
        response_body=response_body,
        event_id=event_id,
        inference_time=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )
    boto3.client("s3").put_object(
        Bucket=bucket,
        Key=key,
        Body=(json.dumps(record) + "\n").encode("utf-8"),
        ContentType="application/json",
    )


def handler(event, _context=None):
    route = (event or {}).get("rawPath") or (event or {}).get("path") or ""
    method = ((event or {}).get("requestContext") or {}).get("http", {}).get("method")
    if method is None:
        method = (event or {}).get("httpMethod", "")
    if method == "GET" and route.rstrip("/").endswith("/health"):
        return _response(200, {"status": "ok"})
    if not _api_key_ok(event or {}):
        return _response(401, {"error": "unauthorized"})

    raw = (event or {}).get("body") or ""
    if (event or {}).get("isBase64Encoded"):
        import base64

        raw = base64.b64decode(raw).decode("utf-8")
    try:
        payload = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return _response(400, {"error": "request body must be JSON"})
    if not isinstance(payload, dict):
        return _response(400, {"error": "request JSON must be an object"})
    missing = _missing_fields(payload)
    if missing:
        return _response(400, {"error": "missing fields", "fields": missing})

    endpoint = os.environ["ENDPOINT_NAME"]
    request_body = json.dumps(payload)
    try:
        response = boto3.client("sagemaker-runtime").invoke_endpoint(
            EndpointName=endpoint,
            ContentType="application/json",
            Accept="application/json",
            Body=request_body.encode("utf-8"),
        )
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "InvokeEndpoint")
        status = 404 if code == "ValidationException" else 502
        return _response(status, {"error": code})

    response_body = response["Body"].read().decode("utf-8")
    _write_capture(request_body, response_body)
    return {
        "statusCode": 200,
        "headers": {"content-type": "application/json"},
        "body": response_body,
    }
