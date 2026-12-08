from pathlib import Path

from mlops.steps.evaluate import evaluate_split
from mlops.steps.process import load_split_csv, prepare_datasets
from mlops.steps.train import train_and_save


def test_process_train_evaluate_promotes_the_first_model(tmp_path: Path):
    summary = prepare_datasets(n_customers=40, n_days=21, seed=7, output_dir=tmp_path)
    assert summary["n_train"] > 0
    assert (tmp_path / "baseline" / "statistics.json").exists()
    assert (tmp_path / "baseline_latest" / "constraints.json").exists()

    model_dir = tmp_path / "model"
    report = train_and_save(
        train=load_split_csv(tmp_path / "train", "train"),
        calibration=load_split_csv(tmp_path / "calibration", "calibration"),
        model_dir=model_dir,
        fast=True,
    )
    assert (model_dir / "runtime.joblib").exists()
    assert report["t_hold"] >= report["t_warn"]

    evaluation = evaluate_split(
        model_dir=model_dir,
        test=load_split_csv(tmp_path / "test", "test"),
        train=load_split_csv(tmp_path / "train", "train"),
        champion=None,
    )
    assert evaluation["promote"] == 1.0
    assert evaluation["pr_auc"] is None or evaluation["pr_auc"] > evaluation["approved_pr_auc"]
    assert evaluation["rules_pr_auc"] is None or evaluation["pr_auc"] >= 0

    blocked = evaluate_split(
        model_dir=model_dir,
        test=load_split_csv(tmp_path / "test", "test"),
        champion={
            "pr_auc": 0.99,
            "recall_at_fpr_0_5pct": 0.9,
            "recall_at_fpr_1pct": 0.9,
            "precision_at_top_100": 0.9,
        },
    )
    assert blocked["promote"] == 0.0
    assert blocked["pr_auc"] <= blocked["approved_pr_auc"]
