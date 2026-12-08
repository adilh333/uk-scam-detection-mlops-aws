"""Fit LightGBM, calibrate on a later window, and save the scoring bundle."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier

from appfraud.config import FEATURE_COLUMNS, MODEL_VERSION
from appfraud.data.features import feature_matrix
from appfraud.data.splits import fit_early_stop_split
from appfraud.model.evaluate import threshold_for_fpr
from appfraud.model.train import PlattCalibrator, _lgbm_params, train_lightgbm, train_typology
from mlops.config import FPR_HOLD, FPR_WARN


def fit_lightgbm(train: pd.DataFrame, *, fast: bool) -> tuple[LGBMClassifier, int]:
    """Use the ported early-stopping fit, and a short fixed fit when the slice is too thin."""
    fit, early = fit_early_stop_split(train)
    can_stop = (
        fit["is_scam"].nunique() > 1
        and early["is_scam"].nunique() > 1
        and len(early) >= 5
        and len(fit) >= 5
    )
    if can_stop:
        model, best = train_lightgbm(fit, early, train, fast=fast, feature_columns=list(FEATURE_COLUMNS))
        return model, best
    budget = 20 if fast else 80
    model = LGBMClassifier(**_lgbm_params(budget, fast))
    model.fit(feature_matrix(train), train["is_scam"].astype(int).to_numpy())
    return model, budget


def train_and_save(
    *,
    train: pd.DataFrame,
    calibration: pd.DataFrame,
    model_dir: Path,
    fast: bool,
    model_version: str = MODEL_VERSION,
) -> dict:
    if train["is_scam"].nunique() < 2:
        raise ValueError("training split needs both classes")

    model, best_iteration = fit_lightgbm(train, fast=fast)
    raw_calibration = model.predict_proba(feature_matrix(calibration))[:, 1]
    labels = calibration["is_scam"].astype(int).to_numpy()
    calibrator = PlattCalibrator().fit(raw_calibration, labels)
    probabilities = np.clip(calibrator.predict(raw_calibration), 0.0, 1.0)
    hold = threshold_for_fpr(labels, probabilities, FPR_HOLD)
    warn = threshold_for_fpr(labels, probabilities, FPR_WARN)
    t_hold = float(hold["threshold"])
    t_warn = float(min(warn["threshold"], t_hold))

    typology = train_typology(train)
    typology_scaler = typology_model = None
    if typology is not None:
        typology_scaler, typology_model, _classes = typology

    model_dir.mkdir(parents=True, exist_ok=True)
    bundle = {
        "model": model,
        "calibrator": calibrator,
        "typology_model": typology_model,
        "typology_scaler": typology_scaler,
        "feature_columns": list(FEATURE_COLUMNS),
        "t_warn": t_warn,
        "t_hold": t_hold,
        "model_version": model_version,
    }
    joblib.dump(bundle, model_dir / "runtime.joblib")
    report = {
        "model_version": model_version,
        "best_iteration": int(best_iteration),
        "t_hold": t_hold,
        "t_warn": t_warn,
        "calibration_rows": int(len(calibration)),
        "fast": bool(fast),
    }
    (model_dir / "train_report.json").write_text(json.dumps(report))
    return report


def _csv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, parse_dates=["timestamp", "account_open_date"])


def _only_csv(directory: Path) -> Path:
    if directory.is_file():
        return directory
    files = sorted(directory.glob("*.csv"))
    if len(files) != 1:
        raise FileNotFoundError(f"expected one csv in {directory}, found {files}")
    return files[0]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Train the APP scam LightGBM bundle")
    parser.add_argument("--train-dir", type=Path, default=Path("/opt/ml/input/data/train"))
    parser.add_argument("--calibration-dir", type=Path, default=Path("/opt/ml/input/data/calibration"))
    parser.add_argument("--model-dir", type=Path, default=Path("/opt/ml/model"))
    parser.add_argument("--fast", default="false")
    parser.add_argument("--model-version", default=MODEL_VERSION)
    args = parser.parse_args(argv)
    fast = str(args.fast).lower() in {"1", "true", "yes"}
    report = train_and_save(
        train=_csv(_only_csv(args.train_dir)),
        calibration=_csv(_only_csv(args.calibration_dir)),
        model_dir=args.model_dir,
        fast=fast,
        model_version=args.model_version,
    )
    print(json.dumps(report))


if __name__ == "__main__":
    main()
