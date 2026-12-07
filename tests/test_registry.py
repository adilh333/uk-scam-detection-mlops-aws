import json

import boto3
from moto import mock_aws

from mlops.registry import (
    champion_metrics,
    latest_package_description,
    metrics_from_description,
    split_s3_uri,
)


def _package(client, group: str, status: str, pr_auc: str):
    response = client.create_model_package(
        ModelPackageGroupName=group,
        ModelPackageDescription="test",
        ModelApprovalStatus=status,
        CustomerMetadataProperties={"pr_auc": pr_auc, "recall_at_fpr_0_5pct": "0.2"},
        InferenceSpecification={
            "Containers": [
                {
                    "Image": "123.dkr.ecr.eu-west-2.amazonaws.com/sklearn:latest",
                    "ModelDataUrl": "s3://bucket/model.tar.gz",
                }
            ],
            "SupportedContentTypes": ["application/json"],
            "SupportedResponseMIMETypes": ["application/json"],
        },
    )
    return response["ModelPackageArn"]


def test_split_s3_uri():
    assert split_s3_uri("s3://artifacts/evaluation/evaluation.json") == (
        "artifacts",
        "evaluation/evaluation.json",
    )


def test_metrics_can_be_read_from_s3_when_metadata_is_absent():
    with mock_aws():
        s3 = boto3.client("s3", region_name="eu-west-2")
        s3.create_bucket(
            Bucket="artifacts",
            CreateBucketConfiguration={"LocationConstraint": "eu-west-2"},
        )
        s3.put_object(
            Bucket="artifacts",
            Key="evaluation/evaluation.json",
            Body=json.dumps({"pr_auc": 0.41, "recall_at_fpr_0_5pct": 0.22}).encode(),
        )
        description = {
            "ModelMetrics": {
                "ModelStatistics": {"S3Uri": "s3://artifacts/evaluation/evaluation.json"}
            }
        }
        assert metrics_from_description(description, s3)["pr_auc"] == 0.41


def test_approved_package_beats_a_newer_pending_one_for_the_champion():
    with mock_aws():
        client = boto3.client("sagemaker", region_name="eu-west-2")
        client.create_model_package_group(
            ModelPackageGroupName="uk-app-scam",
            ModelPackageGroupDescription="test",
        )
        _package(client, "uk-app-scam", "Approved", "0.30")
        _package(client, "uk-app-scam", "PendingManualApproval", "0.80")
        metrics = champion_metrics(client, "uk-app-scam")
        assert metrics["pr_auc"] == 0.30
        approved = latest_package_description(client, "uk-app-scam", ("Approved",))
        assert approved["CustomerMetadataProperties"]["pr_auc"] == "0.30"


def test_pending_package_is_the_champion_until_one_is_approved():
    with mock_aws():
        client = boto3.client("sagemaker", region_name="eu-west-2")
        client.create_model_package_group(
            ModelPackageGroupName="uk-app-scam",
            ModelPackageGroupDescription="test",
        )
        _package(client, "uk-app-scam", "PendingManualApproval", "0.33")
        assert champion_metrics(client, "uk-app-scam")["pr_auc"] == 0.33
        assert latest_package_description(client, "missing", ("Approved",)) is None
