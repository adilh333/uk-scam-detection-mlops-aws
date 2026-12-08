"""Ranking metrics recorded on every pipeline run."""

from __future__ import annotations

import math

import numpy as np

from appfraud.model.evaluate import average_precision, precision_at_k, threshold_for_fpr
from mlops.config import TOP_K


def _clean(value: float) -> float | None:
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return float(value)


def ranking_report(y_true: np.ndarray, scores: np.ndarray, *, k: int = TOP_K) -> dict:
    """PR-AUC, recall at the two false-positive budgets, and precision in the top k.

    Metrics are ranking metrics. Platt scaling is monotone, so they match the
    raw LightGBM score the research repo publishes.
    """
    y_true = np.asarray(y_true).astype(int)
    scores = np.asarray(scores).astype(float)
    used = min(int(k), len(y_true))
    at_half = threshold_for_fpr(y_true, scores, 0.005)
    at_one = threshold_for_fpr(y_true, scores, 0.01)
    return {
        "pr_auc": _clean(average_precision(y_true, scores)),
        "recall_at_fpr_0_5pct": float(at_half["recall"]),
        "recall_at_fpr_1pct": float(at_one["recall"]),
        "fpr_at_0_5pct_budget": float(at_half["fpr"]),
        "fpr_at_1pct_budget": float(at_one["fpr"]),
        "precision_at_top_100": _clean(precision_at_k(y_true, scores, used if used else 1)),
        "precision_at_k": used,
        "n": int(len(y_true)),
        "n_positive": int(y_true.sum()),
    }
