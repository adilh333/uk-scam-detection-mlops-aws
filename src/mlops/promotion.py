"""Decide whether a challenger may be registered against the current champion.

The pipeline condition step reads the numbers this module writes. Registration
is still PendingManualApproval: beating the champion puts a version in the
registry, and a person approves it before it can be served.
"""

from __future__ import annotations

import math
from typing import Any

from mlops.config import RECALL_DROP_TOLERANCE

METRIC_KEYS = (
    "pr_auc",
    "recall_at_fpr_0_5pct",
    "recall_at_fpr_1pct",
    "precision_at_top_100",
)


def _finite(value: Any) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def recall_guard_passes(challenger: dict, champion: dict | None) -> bool:
    """Reject a PR-AUC gain that gives up more than the allowed recall at 0.5% FPR."""
    if champion is None:
        return True
    champion_recall = _finite(champion.get("recall_at_fpr_0_5pct"))
    challenger_recall = _finite(challenger.get("recall_at_fpr_0_5pct"))
    if champion_recall is None or challenger_recall is None:
        return True
    return challenger_recall + RECALL_DROP_TOLERANCE >= champion_recall


def challenger_beats_champion(challenger: dict, champion: dict | None) -> bool:
    """True when PR-AUC is strictly higher and the 0.5% FPR recall guard holds.

    With no champion metrics, any finite PR-AUC is allowed through. A missing
    challenger PR-AUC never registers.
    """
    pr_auc = _finite(challenger.get("pr_auc"))
    if pr_auc is None:
        return False
    if not recall_guard_passes(challenger, champion):
        return False
    if champion is None:
        return True
    approved = _finite(champion.get("pr_auc"))
    if approved is None:
        return True
    return pr_auc > approved


def promotion_numbers(challenger: dict, champion: dict | None) -> dict[str, float]:
    """Numeric fields the SageMaker condition step compares.

    Undefined PR-AUC is written as -1 so the greater-than check fails closed.
    No champion is written as approved_pr_auc -1, which any real score beats.
    """
    pr_auc = _finite(challenger.get("pr_auc"))
    approved = None if champion is None else _finite(champion.get("pr_auc"))
    beats = challenger_beats_champion(challenger, champion)
    return {
        "pr_auc": pr_auc if pr_auc is not None else -1.0,
        "approved_pr_auc": approved if approved is not None else -1.0,
        "recall_ok": 1.0 if recall_guard_passes(challenger, champion) else 0.0,
        "promote": 1.0 if beats else 0.0,
    }
