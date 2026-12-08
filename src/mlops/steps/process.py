"""Generate a seeded Faster Payments draw, split it, and write the baseline."""

from __future__ import annotations

import argparse
import json
import shutil
from pathlib import Path

import pandas as pd

from appfraud.data.features import engineer_features, feature_matrix
from appfraud.data.generate import generate_dataset
from appfraud.data.splits import time_split
from mlops.monitoring.baseline import write_baseline


def prepare_datasets(
    *,
    n_customers: int,
    n_days: int,
    seed: int,
    output_dir: Path,
) -> dict:
    frame = generate_dataset(n_customers=n_customers, n_days=n_days, seed=seed)
    featured = engineer_features(frame)
    window = featured[featured["in_window"] == 1].reset_index(drop=True)
    train, calibration, test = time_split(window)

    output_dir.mkdir(parents=True, exist_ok=True)
    for name, part in ("train", train), ("calibration", calibration), ("test", test):
        directory = output_dir / name
        directory.mkdir(parents=True, exist_ok=True)
        part.to_csv(directory / f"{name}.csv", index=False)

    matrix = feature_matrix(train)
    baseline_dir = output_dir / "baseline"
    latest_dir = output_dir / "baseline_latest"
    write_baseline(matrix, baseline_dir)
    if latest_dir.exists():
        shutil.rmtree(latest_dir)
    shutil.copytree(baseline_dir, latest_dir)

    summary = {
        "n_rows": int(len(featured)),
        "n_train": int(len(train)),
        "n_calibration": int(len(calibration)),
        "n_test": int(len(test)),
        "n_train_scams": int(train["is_scam"].astype(int).sum()),
        "seed": int(seed),
    }
    (output_dir / "summary.json").write_text(json.dumps(summary))
    return summary


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate and split synthetic FPS payments")
    parser.add_argument("--n-customers", type=int, default=4000)
    parser.add_argument("--n-days", type=int, default=90)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trigger", default="manual")
    parser.add_argument("--output-dir", type=Path, default=Path("/opt/ml/processing/output"))
    args = parser.parse_args(argv)
    summary = prepare_datasets(
        n_customers=args.n_customers,
        n_days=args.n_days,
        seed=args.seed,
        output_dir=args.output_dir,
    )
    summary["trigger"] = args.trigger
    print(json.dumps(summary))


if __name__ == "__main__":
    main()


def load_split_csv(directory: Path, name: str) -> pd.DataFrame:
    """Read a split written by ``prepare_datasets``."""
    path = directory / f"{name}.csv"
    if not path.exists():
        candidates = list(directory.glob("*.csv"))
        if len(candidates) != 1:
            raise FileNotFoundError(f"no single csv in {directory}")
        path = candidates[0]
    return pd.read_csv(path, parse_dates=["timestamp", "account_open_date"])
