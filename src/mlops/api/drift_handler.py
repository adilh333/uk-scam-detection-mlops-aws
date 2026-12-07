"""Daily Lambda: compare captured feature rows with the champion baseline.

Publishes ``UkAppScam/Monitoring`` / ``DataQualityViolations``. EventBridge
starts the training pipeline when that alarm enters ALARM. A missing baseline
or a short batch publishes 0 so the alarm stays quiet.
"""

from __future__ import annotations

import os

import boto3
from botocore.exceptions import ClientError

from mlops.config import METRIC_NAME, METRIC_NAMESPACE, MIN_DRIFT_BATCH
from mlops.monitoring.capture import features_from_capture_line
from mlops.monitoring.drift import load_json_document, violations_for_rows
from mlops.registry import baseline_uris_from_description, latest_package_description, split_s3_uri


def _read_s3_json(s3, uri: str) -> dict:
    bucket, key = split_s3_uri(uri)
    body = s3.get_object(Bucket=bucket, Key=key)["Body"].read().decode("utf-8")
    return load_json_document(body)


def _fallback_uris() -> tuple[str | None, str | None]:
    bucket = os.environ.get("ARTIFACT_BUCKET", "").strip()
    prefix = os.environ.get("BASELINE_PREFIX", "baselines/latest").strip("/")
    if not bucket:
        return None, None
    return f"s3://{bucket}/{prefix}/statistics.json", f"s3://{bucket}/{prefix}/constraints.json"


def resolve_baseline(s3, sagemaker_client=None) -> tuple[dict, dict] | None:
    stats_uri, constraints_uri = None, None
    group = os.environ.get("MODEL_PACKAGE_GROUP", "").strip()
    if sagemaker_client is not None and group:
        try:
            description = latest_package_description(sagemaker_client, group, ("Approved",))
        except ClientError:
            description = None
        if description:
            stats_uri, constraints_uri = baseline_uris_from_description(description)
    if not stats_uri or not constraints_uri:
        stats_uri, constraints_uri = _fallback_uris()
    if not stats_uri or not constraints_uri:
        return None
    try:
        return _read_s3_json(s3, stats_uri), _read_s3_json(s3, constraints_uri)
    except ClientError:
        return None


def _captured_rows(s3, *, limit: int = 2000) -> list[dict]:
    bucket = os.environ.get("CAPTURE_BUCKET", "").strip()
    prefix = os.environ.get("CAPTURE_PREFIX", "capture").strip("/") + "/"
    if not bucket:
        return []
    rows: list[dict] = []
    token = None
    while len(rows) < limit:
        kwargs = {"Bucket": bucket, "Prefix": prefix, "MaxKeys": min(500, limit)}
        if token:
            kwargs["ContinuationToken"] = token
        page = s3.list_objects_v2(**kwargs)
        for item in page.get("Contents") or []:
            body = s3.get_object(Bucket=bucket, Key=item["Key"])["Body"].read().decode("utf-8")
            for line in body.splitlines():
                features = features_from_capture_line(line)
                if features is not None:
                    rows.append(features)
                if len(rows) >= limit:
                    break
        if not page.get("IsTruncated") or len(rows) >= limit:
            break
        token = page.get("NextContinuationToken")
    return rows


def _publish(cloudwatch, count: int) -> None:
    cloudwatch.put_metric_data(
        Namespace=os.environ.get("METRIC_NAMESPACE", METRIC_NAMESPACE),
        MetricData=[
            {
                "MetricName": os.environ.get("METRIC_NAME", METRIC_NAME),
                "Value": float(count),
                "Unit": "Count",
            }
        ],
    )


def handler(event, _context=None):
    s3 = boto3.client("s3")
    cloudwatch = boto3.client("cloudwatch")
    sagemaker_client = boto3.client("sagemaker")
    baseline = resolve_baseline(s3, sagemaker_client)
    if baseline is None:
        _publish(cloudwatch, 0)
        return {"violations": 0, "rows": 0, "status": "no_baseline"}
    statistics, constraints = baseline
    rows = _captured_rows(s3)
    found = violations_for_rows(rows, statistics, constraints, min_batch=MIN_DRIFT_BATCH)
    _publish(cloudwatch, len(found))
    return {
        "violations": len(found),
        "rows": len(rows),
        "status": "ok",
        "sample": found[:5],
    }
