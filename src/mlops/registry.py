"""Read the SageMaker Model Registry without importing the SageMaker SDK.

The evaluation job and the drift Lambda both use this module. Keeping it on
boto3 means the Lambda zip stays small.
"""

from __future__ import annotations

import json
from typing import Any

from botocore.exceptions import ClientError

from mlops.promotion import METRIC_KEYS


def split_s3_uri(uri: str) -> tuple[str, str]:
    if not uri.startswith("s3://"):
        raise ValueError(f"not an s3 uri: {uri}")
    rest = uri[5:]
    bucket, _, key = rest.partition("/")
    if not bucket or not key:
        raise ValueError(f"not an s3 uri: {uri}")
    return bucket, key


def metrics_from_mapping(mapping: dict | None) -> dict | None:
    if not mapping or "pr_auc" not in mapping:
        return None
    parsed: dict[str, float] = {}
    for key in METRIC_KEYS:
        if key not in mapping or mapping[key] is None:
            continue
        parsed[key] = float(mapping[key])
    if "pr_auc" not in parsed:
        return None
    return parsed


def _statistics_uri(description: dict) -> str | None:
    metrics = description.get("ModelMetrics") or {}
    statistics = metrics.get("ModelStatistics") or {}
    uri = statistics.get("S3Uri")
    return str(uri) if uri else None


def metrics_from_description(description: dict, s3_client=None) -> dict | None:
    """Champion metrics from package metadata, or from the statistics object in S3."""
    meta = metrics_from_mapping(description.get("CustomerMetadataProperties") or {})
    if meta:
        return meta
    uri = _statistics_uri(description)
    if not uri or s3_client is None:
        return None
    bucket, key = split_s3_uri(uri)
    body = s3_client.get_object(Bucket=bucket, Key=key)["Body"].read()
    payload = json.loads(body)
    return metrics_from_mapping(payload)


def baseline_uris_from_description(description: dict) -> tuple[str | None, str | None]:
    baselines = description.get("DriftCheckBaselines") or {}
    stats = (baselines.get("ModelDataStatistics") or {}).get("S3Uri")
    constraints = (baselines.get("ModelDataConstraints") or {}).get("S3Uri")
    return (str(stats) if stats else None, str(constraints) if constraints else None)


def _creation_key(summary: dict) -> str:
    created = summary.get("CreationTime")
    if created is None:
        return ""
    return created.isoformat() if hasattr(created, "isoformat") else str(created)


def _list_packages(client, group_name: str, status: str) -> list[dict]:
    kwargs: dict[str, Any] = {
        "ModelPackageGroupName": group_name,
        "ModelApprovalStatus": status,
        "MaxResults": 100,
    }
    try:
        response = client.list_model_packages(
            **kwargs,
            SortBy="CreationTime",
            SortOrder="Descending",
        )
    except ClientError:
        response = client.list_model_packages(**kwargs)
    return list(response.get("ModelPackageSummaryList") or [])


def latest_package_description(client, group_name: str, statuses: tuple[str, ...]) -> dict | None:
    """Return the newest package in the first status that has one.

    ``statuses`` is in priority order. Promotion passes Approved then
    PendingManualApproval. Drift passes Approved only, so an unapproved
    challenger does not move the production baseline.
    """
    try:
        for status in statuses:
            summaries = _list_packages(client, group_name, status)
            if not summaries:
                continue
            latest = max(summaries, key=_creation_key)
            arn = latest["ModelPackageArn"]
            return client.describe_model_package(ModelPackageName=arn)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in {"ValidationException", "ResourceNotFound"}:
            return None
        raise
    return None


def champion_metrics(client, group_name: str, s3_client=None) -> dict | None:
    description = latest_package_description(
        client,
        group_name,
        ("Approved", "PendingManualApproval"),
    )
    if description is None:
        return None
    return metrics_from_description(description, s3_client)
