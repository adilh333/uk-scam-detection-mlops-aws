"""Train a small synthetic book and print one score. No AWS account required."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from mlops.inference.handler import predict_fn
from mlops.steps.evaluate import evaluate_split
from mlops.steps.process import load_split_csv, prepare_datasets
from mlops.steps.train import train_and_save


def run_demo(*, n_customers: int = 40, n_days: int = 21, seed: int = 7) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        prepare_datasets(n_customers=n_customers, n_days=n_days, seed=seed, output_dir=root)
        model_dir = root / "model"
        train_and_save(
            train=load_split_csv(root / "train", "train"),
            calibration=load_split_csv(root / "calibration", "calibration"),
            model_dir=model_dir,
            fast=True,
        )
        test = load_split_csv(root / "test", "test")
        report = evaluate_split(model_dir=model_dir, test=test, train=load_split_csv(root / "train", "train"))
        from appfraud.scoring import load_runtime

        runtime = load_runtime(model_dir)
        example = test.iloc[0].to_dict()
        example["timestamp"] = str(example["timestamp"])
        example["account_open_date"] = str(example["account_open_date"])
        scored = predict_fn(example, runtime)
    scored.pop("features", None)
    kept = ("pr_auc", "recall_at_fpr_0_5pct", "promote")
    return {"metrics": {key: report[key] for key in kept}, "example": scored}


def main() -> None:
    print(json.dumps(run_demo(), indent=2, default=str))


if __name__ == "__main__":
    main()
