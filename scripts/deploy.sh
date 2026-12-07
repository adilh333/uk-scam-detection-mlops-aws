#!/usr/bin/env bash
# Apply the stack, then upsert the SageMaker pipeline. Does not start a run.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

if [[ ! -f terraform/backend.hcl ]]; then
  echo "Copy terraform/backend.hcl.example to terraform/backend.hcl and set the state bucket." >&2
  exit 1
fi

terraform -chdir=terraform init -input=false -backend-config=backend.hcl
terraform -chdir=terraform apply -input=false -auto-approve

export AWS_REGION="${AWS_REGION:-eu-west-2}"
export ARTIFACT_BUCKET="$(terraform -chdir=terraform output -raw artifact_bucket)"
export SAGEMAKER_ROLE_ARN="$(terraform -chdir=terraform output -raw sagemaker_role_arn)"
export MODEL_PACKAGE_GROUP="$(terraform -chdir=terraform output -raw model_package_group)"
export PIPELINE_NAME="$(terraform -chdir=terraform output -raw training_pipeline_name)"

python scripts/upsert_pipeline.py
echo "Pipeline ${PIPELINE_NAME} is registered. Start it from the console or the CLI when you are ready."
