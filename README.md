# UK APP scam detection on SageMaker

Portfolio project by **Adil Hussain** (MSc AI), for ML and AI roles in UK financial services.

A customer authorises a Faster Payment. The money has gone. This repository is the production path for a model that scores that payment: a SageMaker Pipeline, the Model Registry, a serverless endpoint, and a monitoring loop that can start the next training run. It does not deploy anything. There are no AWS credentials in the repo, and CI runs against mocked AWS.

The model itself is ported from [uk-app-scam-detection](https://github.com/adilh333/uk-app-scam-detection). That project owns the seeded Faster Payments generator, the point-in-time features, the LightGBM training recipe, the metrics, and the plain-English reason text. This repository does not re-tune that model. It is the MLOps layer around it.

## The problem

Authorised push payment (APP) fraud is the customer being talked into sending the money. Since **7 October 2024** the Payment Systems Regulator's reimbursement requirement has been in force for Faster Payments ([PS25/5](https://www.psr.org.uk/media/rhelv4op/ps25-5-app-scams-reimbursement-consolidated-policy-statement-may-2025.pdf)). The sending payment service provider reimburses the consumer, generally within five business days, up to **£85,000** per claim ([PS24/7](https://www.psr.org.uk/publications/policy-statements/ps247-faster-payments-app-scams-reimbursement-requirement-confirming-the-maximum-level-of-reimbursement/)). The receiving PSP pays the sending PSP **50%** of that reimbursement. UK Finance's [Annual Fraud Report 2026](https://www.ukfinance.org.uk/system/files/2026-06/UK%20Finance%20Annual%20Fraud%20Report%202026.pdf) says **88%** of in-scope APP losses were reimbursed in the first year of the rules, and that APP losses in 2025 were **£576.4 million**.

A score at the moment of payment is a control on that liability. It is not a finding that the customer was careless, and it is not a basis for refusing a reimbursement. The decision this stack serves is narrow: score the payment, hold it when the score clears a tight false-positive budget, and say why in plain English.

There is no public dataset of UK bank APP payments. [PaySim](https://www.kaggle.com/datasets/ealaxi/paysim1) is a mobile-money simulator, and its fraud flag is not APP fraud. Training data here is a seeded synthetic draw in PaySim's columns, with GBP amounts, fictional sort codes, and UK Finance typologies. The research repo documents the generator and the published benchmark. Victim rates are enriched so a model can be estimated. They are not Faster Payments base rates.

## Architecture

```mermaid
flowchart LR
  subgraph pipeline [Training pipeline]
    P[ProcessPayments]
    T[TrainLightGBM]
    E[EvaluateModel]
    C{Beats approved model?}
    R[RegisterModel]
    P --> T --> E --> C
    C -->|yes| R
  end
  R --> MR[(Model Registry)]
  MR --> EP[Serverless endpoint]
  GW[API Gateway] --> L[Score Lambda] --> EP
  L --> CAP[(S3 capture)]
  P --> BL[(Baseline JSON)]
  CAP --> D[Drift Lambda]
  BL --> D
  MR --> D
  D --> CW[CloudWatch alarm]
  CW --> EB[EventBridge]
  SCH[Monthly schedule] --> EB
  EB --> P
```

Region default is **eu-west-2** (London). The endpoint is serverless, so it costs nothing while idle. Instances in the training path are `ml.m5.large`.

## How the loop works

**Data.** `ProcessPayments` runs the ported generator (default 4,000 customers, 90 days, seed 42), builds features from earlier payments only, and cuts a time split: train, then calibration, then test. The same step writes a Model Monitor baseline, `statistics.json` and `constraints.json`, from the training features.

**Train.** LightGBM. The tree count is chosen on a later slice of the training window, then the model is refit on all of train. A Platt calibrator and the thresholds are fit on the calibration window. Hold is the tightest threshold whose false-positive rate there is still within 0.5%. Warn is the same idea at 2%. Rules and logistic regression are scored on the test window and stored in the report. They are not registered.

**Evaluate.** On the test window the job records:

| Metric | Meaning |
| --- | --- |
| PR-AUC | Ranking quality on the raw LightGBM score |
| Recall at 0.5% FPR | Share of scams caught inside a tight review budget |
| Recall at 1% FPR | The same at a slightly wider budget |
| Precision in the top 100 | How clean the head of the queue is |

It then reads the champion from the Model Registry: the latest **Approved** package, or the latest **PendingManualApproval** package if nothing has been approved yet.

**Register.** `RegisterIfBetter` is a SageMaker condition step. A new version is registered only when both are true:

1. Challenger PR-AUC is strictly higher than the champion's. With no champion, any finite PR-AUC passes.
2. Recall at 0.5% FPR has not fallen by more than 2 percentage points.

The new version is `PendingManualApproval`. A person approves it before it becomes the champion the next run is judged against, and before anyone points the endpoint at it. Registration skips SageMaker's paid validation instance. Step results are cached for 30 days, so a rerun with the same inputs does not repeat the work.

**Serve.** `POST /score` on API Gateway calls a Lambda, which calls the serverless endpoint (2 GB memory, max concurrency 2). The response contains:

- `score`, the calibrated probability
- `decision`, `hold` or `allow`, using the 0.5% FPR threshold
- `band`, the research project's allow / warn / hold policy
- `reasons`, the top TreeSHAP contributions, using the research repo's plain-English text
- `warning`, the template warning when the band is warn or hold
- `features`, the model columns, which the drift check reads back

A warn is returned as `decision: allow` with the warning set, so a channel can show it without stopping the payment. The caller supplies history aggregates. This stack does not include a feature store. `GET /health` checks the Lambda only.

**Monitor.** A serverless endpoint cannot turn on SageMaker data capture or Model Monitor, and [Model Monitor is closed to new customers](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor.html). The default loop still produces the artifacts that service would use:

- The score Lambda writes each request and response to S3 in the [Model Monitor capture envelope](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-data-capture.html).
- The pipeline writes the baseline in Model Monitor's statistics and constraints schema, and records that baseline on the model package.
- Once a day a Lambda compares captured feature rows with the **approved** model's baseline: completeness, min/max, and a mean shift of more than three standard deviations (with a small floor). A batch of fewer than 30 rows publishes zero, so a quiet day does not alarm.
- CloudWatch alarm `uk-app-scam-data-quality` on `UkAppScam/Monitoring` / `DataQualityViolations` starts the training pipeline through EventBridge, with `Trigger=drift`. A schedule at 06:00 UTC on the first of the month starts it with `Trigger=schedule`.

Until a model is approved, the daily check falls back to `s3://<artifacts>/baselines/latest/`, which the latest training run overwrites. That baseline is still synthetic. Drift against live traffic is meaningful only after an approved package pins its own baseline.

Set `inference_mode = "realtime"` and `enable_native_model_monitor = true` only on an account that still has Model Monitor and only if you accept a real-time endpoint. Terraform then adds data capture on that endpoint and a daily data-quality schedule pointed at the same baseline files. Both switches default to off.

## Layout

```
src/appfraud/          ported generator, features, training, metrics, reason text
src/mlops/             pipeline, promotion rule, inference, Lambda handlers, drift check
src/*_entry.py         SageMaker entry points (they sit at the root of the uploaded source)
terraform/             S3, IAM, registry, endpoint, API, alarms, EventBridge
.github/workflows/     ci.yml on every push; deploy.yml manual, OIDC, no access keys
tests/                 features, generator, metrics, pipeline definition, moto, inference
```

## Local quickstart

No AWS account is required.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
pytest -q
python -m mlops.demo
```

`pytest` builds the pipeline definition with moto and trains a 40-customer draw locally. `python -m mlops.demo` prints metrics and one scored payment from that same small draw. The pipeline's real default is 4,000 customers and 90 days, which is what the research repo published against. On a laptop that draw is a few seconds of Python; a SageMaker job is dominated by instance startup.

`make ci` runs ruff, pytest, `terraform fmt -check`, and `terraform validate`. Validate uses `terraform init -backend=false` and does not need credentials.

### Score request

The live request carries the payment plus the history aggregates a feature store would have looked up. Confirmation of Payee is `match`, `close_match`, or `no_match`.

```json
{
  "amount_gbp": 2500.0,
  "timestamp": "2025-04-02T22:14:00",
  "account_open_date": "2024-11-01",
  "cop_result": "no_match",
  "is_new_payee": 1,
  "on_beneficiary_list": 0,
  "prior_payments_to_payee": 0,
  "customer_median_amount": 40.0,
  "customer_amount_std": 18.0,
  "customer_prior_txn_count": 12,
  "txn_count_1h": 0,
  "txn_count_24h": 1,
  "txn_count_7d": 4,
  "amount_sum_24h": 40.0,
  "days_since_prev_txn": 2.0,
  "payee_prior_payers": 0,
  "max_name_similarity": 0.2,
  "is_micro_business": 0,
  "is_known_biller": 0,
  "balance_before_gbp": 2600.0
}
```

A hold response has this shape. The numbers are illustrative, not a measured run. `reasons` are the largest TreeSHAP contributions, and the warning sentence is the template the code returns. Neither is a finding that the payee is dishonest.

```json
{
  "score": 0.18,
  "decision": "hold",
  "band": "hold",
  "threshold_hold": 0.13,
  "model_version": "0.1.0",
  "reasons": [
    {
      "feature": "cop_no_match",
      "direction": "increases_risk",
      "text": "Confirmation of Payee found no match on the account name."
    }
  ],
  "warning": "We've paused this payment so you can check it. It looks unusual and could be a scam."
}
```

If `scoring_api_key` is set in Terraform, send it as the `x-api-key` header. Empty means the check is off.

## Deploy and destroy

CI does not deploy. `.github/workflows/deploy.yml` is `workflow_dispatch` only. It assumes an IAM role with GitHub OIDC and stores no access keys. It fails immediately until the repository variables below exist.

Do the first apply from an identity that can create IAM and SageMaker. That apply creates the role GitHub will use later.

1. Create an S3 bucket in eu-west-2 for Terraform state. This stack does not manage that bucket, so `make destroy` cannot delete the state.
2. `cp terraform/backend.hcl.example terraform/backend.hcl` and set the bucket name. The key in the example is `uk-app-scam/terraform.tfstate`.
3. Choose the OIDC provider. Set `create_github_oidc_provider = true` if this account does not already have one, and set `terraform_state_bucket` to the same bucket. If the provider already exists, leave the flag false and set `github_oidc_provider_arn`. The trust policy allows only `.github/workflows/deploy.yml` on `main`.
4. From a virtualenv with `requirements.txt` installed, run `make deploy`. Terraform applies, then `scripts/upsert_pipeline.py` creates or updates the pipeline. It does not start a training run, and it does not create the endpoint (`enable_endpoint` defaults to false).
5. Start the pipeline when you want a model (`aws sagemaker start-pipeline-execution`, or the console). If the run beats the champion it registers a version as pending. Approve it in the registry if it should be served.
6. Apply again with `enable_endpoint = true` and `model_data_url` set to that version's `model.tar.gz`. The serverless endpoint and the API then have something to call.
7. In the GitHub repository settings, set variables `AWS_DEPLOY_ROLE_ARN` (the `deploy_role_arn` output) and `TF_STATE_BUCKET`. Run the deploy workflow from `main` when you want a later plan, apply, or destroy.

`make destroy` destroys the project resources. With the default `force_destroy_buckets = true`, the three project buckets are deleted with their objects. Set that to false before using the stack for anything you need to keep. The state bucket is left in place.

Buckets use SSE-S3, block public access, and expire generated data (90 days), non-current model versions (30 days), and captured requests (30 days).

The optional `Dockerfile` installs LightGBM into the sklearn image so a serverless cold start does not pip-install it. The default endpoint uses the managed image and installs `src/requirements.txt` from the model archive on startup. Build and push the image only if cold starts are too slow for the channel, then set `sklearn_image_uri`.

## Cost estimate

**These are estimates, not a quote.** AWS bills SageMaker in US dollars, and the rates differ by region. The instance rate used here is the US East (N. Virginia) on-demand price for `ml.m5.large`, **$0.115 per hour**, taken from the AWS Price List as republished on 14 November 2026 ([CloudRoute](https://www.cloudroutehq.com/aws/sage-maker-pricing)). The serverless rate used here is **$0.00004 per second at 2 GB**, plus **$0.016 per GB** of data processed, from public write-ups of that price list ([LeanOps, 10 October 2026](https://leanopstech.com/blog/sagemaker-inference-options-cost/), [Clowdey, 16 November 2026](https://clowdey.ai/blog/sagemaker-costs/)). Confirm both on the [SageMaker pricing page](https://aws.amazon.com/sagemaker/pricing/) for **Europe (London)** before spending. London is usually a few percent higher than Virginia. API Gateway HTTP APIs are $1.00 per million requests. A CloudWatch dashboard is $3.00 per month, and a standard alarm is $0.10 per month.

Assumptions for the default stack (serverless, native Model Monitor off, one training run a month, no extra drift-triggered run):

| Item | Assumption | Estimate |
| --- | --- | ---: |
| Training pipeline | 3 jobs on ml.m5.large, 20 minutes each, including startup and the LightGBM install | $0.12 |
| Drift check | One Lambda a day, a few seconds, inside the Lambda free tier at this volume | $0.00 |
| Serverless endpoint | 10,000 scores a month, 0.5 seconds each at 2 GB, including some cold starts | $0.20 |
| Data processed | A few tens of MB in and out | under $0.01 |
| API Gateway | 10,000 HTTP requests | $0.01 |
| S3 | Under 5 GB of data, models, and 30 days of capture | about $0.15 |
| CloudWatch | 1 dashboard, 2 alarms, a small amount of logs | about $4 |
| **Default month** | | **about $5** |

The dashboard is most of that bill. Step caching can make a no-change pipeline rerun cheaper than the $0.12 above. A drift alarm that actually retrains adds another pipeline run.

A real-time endpoint, which native Model Monitor would require, is a different bill: 730 hours of `ml.m5.large` is about **$84** at the Virginia rate, before a daily monitoring job. That is why the default is serverless and the native schedule is off. No NAT gateway, no provisioned concurrency, and no GPU are in either figure.

## Limitations

- The data is synthetic and the scam rate is enriched. Do not quote the research repo's test metrics as a production false-positive rate. A model that looks precise on this draw will look much less precise at a real Faster Payments base rate. The research README works that arithmetic through.
- This is not a live control and not a reimbursement decision. The £85,000 cap and the 50% share are modelled in the ported cost helpers. The optional £100 excess and the gross-negligence exception are not.
- Sort codes and account numbers are hashes of fictional payee ids.
- The caller must pass point-in-time aggregates. Getting those wrong is label leakage or a blind model.
- Serverless cold starts can be several seconds, and longer on the first call while LightGBM installs. API Gateway's integration timeout is 30 seconds.
- Explanations are LightGBM TreeSHAP via `pred_contrib`, rendered with the research repo's reason text. The `shap` package is not installed on the endpoint.
- The pipeline is the SageMaker Python SDK **v2** Pipeline DSL, pinned below v3.
- Native Model Monitor is in the Terraform and off by default. A new account cannot enable it, and a serverless endpoint cannot host it.
- The GitHub deploy role can manage this project's SageMaker, Lambda, API Gateway, EventBridge, CloudWatch, and IAM roles. The first apply still needs a broader identity, because the role cannot create itself.

## Before a real deploy

1. Agree the account, the budget, and that synthetic data is acceptable for a first pipeline run.
2. Create the state bucket and `terraform/backend.hcl`.
3. Decide who owns the GitHub OIDC provider, then set `create_github_oidc_provider` or `github_oidc_provider_arn`, and `terraform_state_bucket`.
4. Run `make deploy` from an admin-capable profile. Confirm the SageMaker role can pull the sklearn image. The execution role's ECR statement names the image accounts the SDK resolved in eu-west-2 (`764974769150` for sklearn, `749857270468` for Model Monitor).
5. Start one pipeline execution and read `evaluation.json` before approving anything.
6. Approve a package in the registry, then apply `enable_endpoint` and `model_data_url`.
7. Set GitHub variables `AWS_DEPLOY_ROLE_ARN` and `TF_STATE_BUCKET`. Do not create access keys.
8. Set `scoring_api_key` if the API should not be open. It is stored in Terraform state.
9. Leave `enable_native_model_monitor` false unless AWS Support has confirmed the account still has Model Monitor, and you have accepted the real-time endpoint cost.
10. Set `force_destroy_buckets = false` if anyone will put data in the buckets that must survive a destroy.
