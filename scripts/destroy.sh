#!/usr/bin/env bash
# Destroy the stack. The Terraform state bucket is not part of this stack.
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

if [[ ! -f terraform/backend.hcl ]]; then
  echo "Copy terraform/backend.hcl.example to terraform/backend.hcl and set the state bucket." >&2
  exit 1
fi

terraform -chdir=terraform init -input=false -backend-config=backend.hcl
terraform -chdir=terraform destroy -input=false -auto-approve
echo "Project resources destroyed. The state bucket was left in place."
