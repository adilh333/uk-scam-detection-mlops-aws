export SAGEMAKER_SUPPRESS_V2_WARNING ?= 1
export PYTHONPATH := src

.PHONY: install test lint tf-fmt tf-validate ci deploy destroy

install:
	pip install -r requirements-dev.txt

test:
	pytest -q

lint:
	ruff check src tests scripts

tf-fmt:
	terraform -chdir=terraform fmt -check -recursive

tf-validate:
	terraform -chdir=terraform init -backend=false -input=false
	terraform -chdir=terraform validate

ci: lint test tf-fmt tf-validate

deploy:
	bash scripts/deploy.sh

destroy:
	bash scripts/destroy.sh
