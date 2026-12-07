"""Create or update the training pipeline. Requires AWS credentials. Not used in CI."""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import boto3
from sagemaker.workflow.pipeline_context import PipelineSession

from mlops.config import MODEL_PACKAGE_GROUP, PIPELINE_NAME, REGION
from mlops.pipeline import build_training_pipeline


def main() -> None:
    region = os.environ.get("AWS_REGION", REGION)
    bucket = os.environ["ARTIFACT_BUCKET"]
    role = os.environ["SAGEMAKER_ROLE_ARN"]
    group = os.environ.get("MODEL_PACKAGE_GROUP", MODEL_PACKAGE_GROUP)
    name = os.environ.get("PIPELINE_NAME", PIPELINE_NAME)
    session = PipelineSession(boto_session=boto3.Session(region_name=region), default_bucket=bucket)
    pipeline = build_training_pipeline(
        session=session,
        role=role,
        bucket=bucket,
        pipeline_name=name,
        model_package_group=group,
    )
    pipeline.upsert(role_arn=role)
    print(f"upserted {pipeline.name} in {region}")


if __name__ == "__main__":
    main()
