"""Score the held-out window and write the promotion report."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from appfraud.data.features import feature_matrix
from appfraud.model.train import rules_raw_score, train_logistic
from appfraud.scoring import load_runtime
from mlops.evaluation import ranking_report
from mlops.promotion import promotion_numbers


def _csv(path: Path) -> pd.DataFrame:
    if path.is_dir():
        files = sorted(path.glob("*.csv"))
        if len(files) != 1:
            raise FileNotFoundError(f"expected one csv in {path}")
        path = files[0]
    return pd.read_csv(path, parse_dates=["timestamp", "account_open_date"])


def _baseline_pr_auc(train: pd.DataFrame | None, test: pd.DataFrame, y_true: np.ndarray) -> dict:
    """Rules and logistic PR-AUC on the same test window. They are not registered."""
    report: dict[str, float | None] = {"rules_pr_auc": None, "logistic_pr_auc": None}
    if test["is_scam"].nunique() < 2:
        return report
    rules = ranking_report(y_true, rules_raw_score(test))
    report["rules_pr_auc"] = rules["pr_auc"]
    if train is None or train["is_scam"].nunique() < 2:
        return report
    logistic = train_logistic(train)
    scores = logistic.predict_proba(feature_matrix(test))[:, 1]
    report["logistic_pr_auc"] = ranking_report(y_true, scores)["pr_auc"]
    return report


def evaluate_split(
    *,
    model_dir: Path,
    test: pd.DataFrame,
    train: pd.DataFrame | None = None,
    champion: dict | None = None,
) -> dict:
    runtime = load_runtime(model_dir)
    matrix = test.loc[:, runtime.feature_columns].astype(float)
    raw = runtime.model.predict_proba(matrix)[:, 1]
    y_true = test["is_scam"].astype(int).to_numpy()
    ranking = ranking_report(y_true, raw)
    numbers = promotion_numbers(ranking, champion)
    report = {
        **ranking,
        **numbers,
        "model_version": runtime.model_version,
        "t_hold": float(runtime.t_hold),
        "t_warn": float(runtime.t_warn),
        "champion_present": champion is not None,
        **_baseline_pr_auc(train, test, y_true),
    }
    return report


def write_report(report: dict, output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / "evaluation.json"
    path.write_text(json.dumps(report))
    return path


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate a trained bundle and set the promote flag")
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--test-dir", type=Path, required=True)
    parser.add_argument("--train-dir", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=Path("/opt/ml/processing/output/evaluation"))
    parser.add_argument("--champion-metrics", type=Path, default=None)
    parser.add_argument("--model-package-group", default="")
    args = parser.parse_args(argv)

    champion = None
    if args.champion_metrics is not None:
        champion = json.loads(args.champion_metrics.read_text())
    elif args.model_package_group:
        import boto3

        from mlops.registry import champion_metrics

        champion = champion_metrics(
            boto3.client("sagemaker"),
            args.model_package_group,
            s3_client=boto3.client("s3"),
        )

    train = _csv(args.train_dir) if args.train_dir else None
    report = evaluate_split(
        model_dir=args.model_dir,
        test=_csv(args.test_dir),
        train=train,
        champion=champion,
    )
    path = write_report(report, args.output_dir)
    print(path.read_text())


if __name__ == "__main__":
    main()
