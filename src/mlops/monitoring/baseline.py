"""Model Monitor statistics and constraints from the training feature matrix.

The files follow the tabular baseline schema SageMaker Model Monitor reads.
The drift Lambda applies the same constraints. Native Model Monitor, when an
account still has it, can point at these objects without a second generator.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from appfraud.config import FEATURE_COLUMNS


def build_baseline(frame: pd.DataFrame) -> tuple[dict, dict]:
    """Return ``(statistics, constraints)`` for the model feature columns."""
    missing = [column for column in FEATURE_COLUMNS if column not in frame.columns]
    if missing:
        raise ValueError(f"baseline frame is missing features: {missing}")

    statistics_features: list[dict] = []
    constraint_features: list[dict] = []
    for column in FEATURE_COLUMNS:
        values = frame[column].astype(float)
        present = values.dropna()
        count = int(len(present))
        missing_count = int(values.isna().sum())
        if count:
            mean = float(present.mean())
            std = float(present.std(ddof=0))
            minimum = float(present.min())
            maximum = float(present.max())
            total = float(present.sum())
        else:
            mean = std = minimum = maximum = total = 0.0
        pad = max((maximum - minimum) * 0.1, 1e-6)
        statistics_features.append(
            {
                "name": column,
                "inferred_type": "Fractional",
                "numerical_statistics": {
                    "common": {"num_present": count, "num_missing": missing_count},
                    "mean": mean,
                    "sum": total,
                    "std_dev": std,
                    "min": minimum,
                    "max": maximum,
                },
            }
        )
        constraint_features.append(
            {
                "name": column,
                "inferred_type": "Fractional",
                "completeness": 1.0,
                "num_constraints": {
                    "is_non_negative": False,
                    "min": minimum - pad,
                    "max": maximum + pad,
                },
            }
        )

    statistics = {
        "version": 0.0,
        "dataset": {"item_count": int(len(frame))},
        "features": statistics_features,
    }
    constraints = {
        "version": 0.0,
        "features": constraint_features,
        "monitoring_config": {
            "evaluate_constraints": "Enabled",
            "emit_metrics": "Enabled",
            "datatype_check_threshold": 1.0,
            "domain_content_threshold": 1.0,
        },
    }
    return statistics, constraints


def write_baseline(frame: pd.DataFrame, directory: Path) -> tuple[Path, Path]:
    statistics, constraints = build_baseline(frame)
    directory.mkdir(parents=True, exist_ok=True)
    statistics_path = directory / "statistics.json"
    constraints_path = directory / "constraints.json"
    statistics_path.write_text(json.dumps(statistics))
    constraints_path.write_text(json.dumps(constraints))
    return statistics_path, constraints_path
