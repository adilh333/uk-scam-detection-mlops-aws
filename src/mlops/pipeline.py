"""SageMaker pipeline that registers a model only when it beats the champion.

Steps, in order:

1. ProcessPayments generates the seeded Faster Payments draw and the baseline.
2. TrainLightGBM fits the ported LightGBM model and Platt calibrator.
3. EvaluateModel writes PR-AUC, recall at 0.5% and 1% FPR, and precision in
   the top 100, plus the champion's PR-AUC.
4. RegisterIfBetter registers a PendingManualApproval version only when the
   challenger's PR-AUC is higher and recall at 0.5% FPR has not dropped by
   more than the allowed tolerance.

Building this object does not call SageMaker. ``pipeline.upsert`` does.
"""

from __future__ import annotations

from pathlib import Path

from sagemaker.drift_check_baselines import DriftCheckBaselines
from sagemaker.inputs import TrainingInput
from sagemaker.model_metrics import MetricsSource, ModelMetrics
from sagemaker.processing import FrameworkProcessor, ProcessingInput, ProcessingOutput
from sagemaker.sklearn.estimator import SKLearn
from sagemaker.workflow.condition_step import ConditionStep
from sagemaker.workflow.conditions import ConditionGreaterThan, ConditionGreaterThanOrEqualTo
from sagemaker.workflow.functions import Join, JsonGet
from sagemaker.workflow.parameters import ParameterInteger, ParameterString
from sagemaker.workflow.pipeline import Pipeline
from sagemaker.workflow.pipeline_context import PipelineSession
from sagemaker.workflow.properties import PropertyFile
from sagemaker.workflow.step_collections import RegisterModel
from sagemaker.workflow.steps import CacheConfig, ProcessingStep, TrainingStep

from mlops.config import (
    FRAMEWORK_VERSION,
    INSTANCE_TYPE,
    MAX_RUNTIME_SECONDS,
    MODEL_PACKAGE_GROUP,
    PIPELINE_NAME,
    VOLUME_SIZE_GB,
)

SRC = Path(__file__).resolve().parents[1]
CACHE = CacheConfig(enable_caching=True, expire_after="P30D")


def _processor(session: PipelineSession, role: str, name: str) -> FrameworkProcessor:
    return FrameworkProcessor(
        estimator_cls=SKLearn,
        framework_version=FRAMEWORK_VERSION,
        role=role,
        instance_type=INSTANCE_TYPE,
        instance_count=1,
        py_version="py3",
        volume_size_in_gb=VOLUME_SIZE_GB,
        max_runtime_in_seconds=MAX_RUNTIME_SECONDS,
        sagemaker_session=session,
        base_job_name=name,
    )


def _s3_file(step, output_name: str, filename: str):
    return Join(
        on="/",
        values=[
            step.properties.ProcessingOutputConfig.Outputs[output_name].S3Output.S3Uri,
            filename,
        ],
    )


def build_training_pipeline(
    *,
    session: PipelineSession,
    role: str,
    bucket: str,
    pipeline_name: str = PIPELINE_NAME,
    model_package_group: str = MODEL_PACKAGE_GROUP,
) -> Pipeline:
    seed = ParameterInteger(name="Seed", default_value=42)
    n_customers = ParameterInteger(name="NCustomers", default_value=4000)
    n_days = ParameterInteger(name="NDays", default_value=90)
    group = ParameterString(name="ModelPackageGroup", default_value=model_package_group)
    trigger = ParameterString(name="Trigger", default_value="manual")

    processor = _processor(session, role, "uk-app-scam-process")
    process_args = processor.run(
        code="process_entry.py",
        source_dir=str(SRC),
        arguments=[
            "--n-customers",
            n_customers,
            "--n-days",
            n_days,
            "--seed",
            seed,
            "--trigger",
            trigger,
            "--output-dir",
            "/opt/ml/processing/output",
        ],
        outputs=[
            ProcessingOutput(output_name="train", source="/opt/ml/processing/output/train"),
            ProcessingOutput(output_name="calibration", source="/opt/ml/processing/output/calibration"),
            ProcessingOutput(output_name="test", source="/opt/ml/processing/output/test"),
            ProcessingOutput(output_name="baseline", source="/opt/ml/processing/output/baseline"),
            ProcessingOutput(
                output_name="baseline_latest",
                source="/opt/ml/processing/output/baseline_latest",
                destination=f"s3://{bucket}/baselines/latest",
            ),
        ],
    )
    step_process = ProcessingStep(
        name="ProcessPayments",
        step_args=process_args,
        cache_config=CACHE,
    )

    estimator = SKLearn(
        entry_point="train_entry.py",
        source_dir=str(SRC),
        role=role,
        instance_count=1,
        instance_type=INSTANCE_TYPE,
        framework_version=FRAMEWORK_VERSION,
        py_version="py3",
        sagemaker_session=session,
        output_path=f"s3://{bucket}/models",
        volume_size=VOLUME_SIZE_GB,
        max_run=MAX_RUNTIME_SECONDS,
        base_job_name="uk-app-scam-train",
        hyperparameters={"fast": "false", "model-version": "0.1.0"},
    )
    train_args = estimator.fit(
        inputs={
            "train": TrainingInput(
                s3_data=step_process.properties.ProcessingOutputConfig.Outputs["train"].S3Output.S3Uri
            ),
            "calibration": TrainingInput(
                s3_data=step_process.properties.ProcessingOutputConfig.Outputs[
                    "calibration"
                ].S3Output.S3Uri
            ),
        }
    )
    step_train = TrainingStep(
        name="TrainLightGBM",
        step_args=train_args,
        depends_on=[step_process],
        cache_config=CACHE,
    )

    evaluation_report = PropertyFile(
        name="EvaluationReport",
        output_name="evaluation",
        path="evaluation.json",
    )
    evaluator = _processor(session, role, "uk-app-scam-eval")
    eval_args = evaluator.run(
        code="evaluate_entry.py",
        source_dir=str(SRC),
        arguments=[
            "--model-dir",
            "/opt/ml/processing/model",
            "--test-dir",
            "/opt/ml/processing/test",
            "--train-dir",
            "/opt/ml/processing/train",
            "--output-dir",
            "/opt/ml/processing/output/evaluation",
            "--model-package-group",
            group,
        ],
        inputs=[
            ProcessingInput(
                source=step_train.properties.ModelArtifacts.S3ModelArtifacts,
                destination="/opt/ml/processing/model",
                input_name="model",
            ),
            ProcessingInput(
                source=step_process.properties.ProcessingOutputConfig.Outputs["test"].S3Output.S3Uri,
                destination="/opt/ml/processing/test",
                input_name="test",
            ),
            ProcessingInput(
                source=step_process.properties.ProcessingOutputConfig.Outputs["train"].S3Output.S3Uri,
                destination="/opt/ml/processing/train",
                input_name="train",
            ),
        ],
        outputs=[
            ProcessingOutput(
                output_name="evaluation",
                source="/opt/ml/processing/output/evaluation",
            )
        ],
    )
    step_eval = ProcessingStep(
        name="EvaluateModel",
        step_args=eval_args,
        property_files=[evaluation_report],
        depends_on=[step_train],
        cache_config=CACHE,
    )

    def metric(path: str) -> JsonGet:
        return JsonGet(
            step_name=step_eval.name,
            property_file=evaluation_report,
            json_path=path,
        )

    register = RegisterModel(
        name="RegisterModel",
        estimator=estimator,
        model_data=step_train.properties.ModelArtifacts.S3ModelArtifacts,
        content_types=["application/json"],
        response_types=["application/json"],
        inference_instances=["ml.m5.large"],
        transform_instances=["ml.m5.large"],
        model_package_group_name=group,
        approval_status="PendingManualApproval",
        description="UK APP scam LightGBM. A person approves it before it is served.",
        model_metrics=ModelMetrics(
            model_statistics=MetricsSource(
                s3_uri=_s3_file(step_eval, "evaluation", "evaluation.json"),
                content_type="application/json",
            )
        ),
        drift_check_baselines=DriftCheckBaselines(
            model_data_statistics=MetricsSource(
                s3_uri=_s3_file(step_process, "baseline", "statistics.json"),
                content_type="application/json",
            ),
            model_data_constraints=MetricsSource(
                s3_uri=_s3_file(step_process, "baseline", "constraints.json"),
                content_type="application/json",
            ),
        ),
        skip_model_validation="All",
        entry_point="inference_entry.py",
        source_dir=str(SRC),
        customer_metadata_properties={
            "pr_auc": metric("pr_auc"),
            "recall_at_fpr_0_5pct": metric("recall_at_fpr_0_5pct"),
            "recall_at_fpr_1pct": metric("recall_at_fpr_1pct"),
            "precision_at_top_100": metric("precision_at_top_100"),
        },
    )
    register_if_better = ConditionStep(
        name="RegisterIfBetter",
        depends_on=[step_eval],
        conditions=[
            ConditionGreaterThan(left=metric("pr_auc"), right=metric("approved_pr_auc")),
            ConditionGreaterThanOrEqualTo(left=metric("recall_ok"), right=1.0),
        ],
        if_steps=[register],
        else_steps=[],
    )
    return Pipeline(
        name=pipeline_name,
        parameters=[seed, n_customers, n_days, group, trigger],
        steps=[step_process, step_train, step_eval, register_if_better],
        sagemaker_session=session,
    )
