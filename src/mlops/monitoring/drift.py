"""Constraint checks against a Model Monitor baseline.

Pure Python so the daily Lambda can run it without pandas. A batch smaller
than ``min_batch`` returns no violations: an empty demo day must not page
anyone or retrain the model.
"""

from __future__ import annotations

import json
from typing import Any

from mlops.config import MEAN_SHIFT_FLOOR, MEAN_SHIFT_STD_MULTIPLIER, MIN_DRIFT_BATCH


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def violations_for_rows(
    rows: list[dict],
    statistics: dict,
    constraints: dict,
    *,
    min_batch: int = MIN_DRIFT_BATCH,
) -> list[dict]:
    if len(rows) < min_batch:
        return []

    stats_by_name = {feature["name"]: feature for feature in statistics.get("features", [])}
    found: list[dict] = []
    for feature in constraints.get("features", []):
        name = feature["name"]
        present = [number for row in rows if (number := _number(row.get(name))) is not None]
        completeness = len(present) / len(rows) if rows else 0.0
        required = float(feature.get("completeness", 1.0))
        if completeness + 1e-12 < required:
            found.append(
                {
                    "feature": name,
                    "check": "completeness",
                    "observed": completeness,
                    "expected": required,
                }
            )
        bounds = feature.get("num_constraints") or {}
        if present and "min" in bounds and min(present) < float(bounds["min"]):
            found.append(
                {
                    "feature": name,
                    "check": "min",
                    "observed": min(present),
                    "expected": float(bounds["min"]),
                }
            )
        if present and "max" in bounds and max(present) > float(bounds["max"]):
            found.append(
                {
                    "feature": name,
                    "check": "max",
                    "observed": max(present),
                    "expected": float(bounds["max"]),
                }
            )
        numerical = (stats_by_name.get(name) or {}).get("numerical_statistics") or {}
        if present and "mean" in numerical:
            baseline_mean = float(numerical["mean"])
            baseline_std = float(numerical.get("std_dev") or 0.0)
            observed = sum(present) / len(present)
            limit = max(MEAN_SHIFT_STD_MULTIPLIER * baseline_std, MEAN_SHIFT_FLOOR)
            if abs(observed - baseline_mean) > limit:
                found.append(
                    {
                        "feature": name,
                        "check": "mean_shift",
                        "observed": observed,
                        "expected": baseline_mean,
                        "limit": limit,
                    }
                )
    return found


def load_json_document(text: str) -> dict:
    payload = json.loads(text)
    if not isinstance(payload, dict):
        raise ValueError("baseline document must be a JSON object")
    return payload
