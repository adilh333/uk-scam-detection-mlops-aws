import json
from pathlib import Path

import boto3
from moto import mock_aws

from mlops.pipeline import build_training_pipeline


def _walk(steps):
    for step in steps:
        yield step
        arguments = step.get("Arguments") or {}
        for key in ("IfSteps", "ElseSteps"):
            yield from _walk(arguments.get(key) or step.get(key) or [])


def test_pipeline_definition_registers_only_behind_the_condition():
    with mock_aws():
        region = "eu-west-2"
        bucket = "uk-app-scam-artifacts"
        s3 = boto3.client("s3", region_name=region)
        s3.create_bucket(Bucket=bucket, CreateBucketConfiguration={"LocationConstraint": region})
        iam = boto3.client("iam", region_name=region)
        iam.create_role(
            RoleName="uk-app-scam-sagemaker",
            AssumeRolePolicyDocument=json.dumps(
                {
                    "Version": "2012-10-17",
                    "Statement": [
                        {
                            "Effect": "Allow",
                            "Principal": {"Service": "sagemaker.amazonaws.com"},
                            "Action": "sts:AssumeRole",
                        }
                    ],
                }
            ),
        )
        role = iam.get_role(RoleName="uk-app-scam-sagemaker")["Role"]["Arn"]
        boto_session = boto3.Session(region_name=region)
        from sagemaker.workflow.pipeline_context import PipelineSession

        session = PipelineSession(boto_session=boto_session, default_bucket=bucket)
        pipeline = build_training_pipeline(session=session, role=role, bucket=bucket)
        definition = json.loads(pipeline.definition())

    for leftover in (Path(__file__).resolve().parents[1] / "src").glob("_repack_*"):
        leftover.unlink(missing_ok=True)

    names = [step["Name"] for step in definition["Steps"]]
    assert names == ["ProcessPayments", "TrainLightGBM", "EvaluateModel", "RegisterIfBetter"]
    condition = definition["Steps"][-1]
    assert condition["Type"] == "Condition"
    conditions = condition["Arguments"]["Conditions"]
    rendered = json.dumps(conditions)
    assert "pr_auc" in rendered
    assert "approved_pr_auc" in rendered
    assert "recall_ok" in rendered
    if_steps = [step["Name"] for step in _walk(condition["Arguments"]["IfSteps"])]
    assert any("RegisterModel" in name for name in if_steps)
    assert definition["Parameters"]
    parameter_names = {item["Name"] for item in definition["Parameters"]}
    assert {"Seed", "NCustomers", "NDays", "ModelPackageGroup", "Trigger"} <= parameter_names
