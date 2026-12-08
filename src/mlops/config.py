"""Names and thresholds shared by the pipeline, the endpoint, and Terraform."""

from __future__ import annotations

REGION = "eu-west-2"
PIPELINE_NAME = "uk-app-scam-training"
MODEL_PACKAGE_GROUP = "uk-app-scam"
ENDPOINT_NAME = "uk-app-scam"
METRIC_NAMESPACE = "UkAppScam/Monitoring"
METRIC_NAME = "DataQualityViolations"

# Sklearn container the SageMaker SDK resolves in eu-west-2.
FRAMEWORK_VERSION = "1.4-2"
SKLEARN_IMAGE_URI = (
    "764974769150.dkr.ecr.eu-west-2.amazonaws.com/sagemaker-scikit-learn:1.4-2-cpu-py3"
)
MODEL_MONITOR_IMAGE_URI = (
    "749857270468.dkr.ecr.eu-west-2.amazonaws.com/sagemaker-model-monitor-analyzer"
)

INSTANCE_TYPE = "ml.m5.large"
VOLUME_SIZE_GB = 20
MAX_RUNTIME_SECONDS = 3600

# Drift is not raised on a handful of requests. A quiet demo day stays quiet.
MIN_DRIFT_BATCH = 30
MEAN_SHIFT_STD_MULTIPLIER = 3.0
MEAN_SHIFT_FLOOR = 0.05

FPR_HOLD = 0.005
FPR_WARN = 0.02
RECALL_DROP_TOLERANCE = 0.02
TOP_K = 100
REASON_LIMIT = 4
