from mlops.promotion import challenger_beats_champion, promotion_numbers


def _metrics(pr_auc: float, recall: float) -> dict:
    return {
        "pr_auc": pr_auc,
        "recall_at_fpr_0_5pct": recall,
        "recall_at_fpr_1pct": recall,
        "precision_at_top_100": 0.5,
    }


def test_first_finite_model_registers_when_there_is_no_champion():
    assert challenger_beats_champion(_metrics(0.2, 0.1), None) is True
    numbers = promotion_numbers(_metrics(0.2, 0.1), None)
    assert numbers["promote"] == 1.0
    assert numbers["approved_pr_auc"] == -1.0
    assert numbers["pr_auc"] > numbers["approved_pr_auc"]


def test_equal_pr_auc_does_not_register():
    champion = _metrics(0.4, 0.3)
    assert challenger_beats_champion(_metrics(0.4, 0.3), champion) is False


def test_higher_pr_auc_with_a_small_recall_drop_registers():
    champion = _metrics(0.4, 0.30)
    challenger = _metrics(0.45, 0.29)
    assert challenger_beats_champion(challenger, champion) is True


def test_recall_collapse_blocks_registration():
    champion = _metrics(0.4, 0.30)
    challenger = _metrics(0.55, 0.10)
    assert challenger_beats_champion(challenger, champion) is False
    numbers = promotion_numbers(challenger, champion)
    assert numbers["promote"] == 0.0
    assert numbers["recall_ok"] == 0.0


def test_missing_pr_auc_fails_closed():
    assert challenger_beats_champion({"pr_auc": None}, None) is False
    numbers = promotion_numbers({"pr_auc": float("nan"), "recall_at_fpr_0_5pct": 0.2}, None)
    assert numbers["pr_auc"] == -1.0
    assert numbers["promote"] == 0.0
