import json

import numpy as np
import pytest

from appfraud.config import FEATURE_COLUMNS
from appfraud.model.explain import describe_reason
from appfraud.scoring import Runtime
from mlops.inference.contract import REQUIRED_FIELDS
from mlops.inference.handler import input_fn, output_fn, predict_fn


class _ConstantModel:
    def predict_proba(self, matrix):
        column = matrix.columns.get_loc("cop_no_match")
        score = 0.2 + 0.6 * matrix.iloc[:, column].to_numpy()
        score = np.clip(score, 0.01, 0.99)
        return np.column_stack([1 - score, score])

    @property
    def booster_(self):
        return self

    def predict(self, matrix, pred_contrib=False):
        assert pred_contrib
        contrib = np.zeros((len(matrix), len(FEATURE_COLUMNS) + 1))
        cop = FEATURE_COLUMNS.index("cop_no_match")
        contrib[:, cop] = matrix["cop_no_match"].to_numpy()
        return contrib


class _IdentityCalibrator:
    def predict(self, raw):
        return np.asarray(raw, dtype=float)


def _runtime(**overrides) -> Runtime:
    runtime = Runtime(
        model=_ConstantModel(),
        calibrator=_IdentityCalibrator(),
        typology_model=None,
        typology_scaler=None,
        feature_columns=list(FEATURE_COLUMNS),
        t_warn=0.4,
        t_hold=0.7,
        model_version="test",
    )
    for key, value in overrides.items():
        setattr(runtime, key, value)
    return runtime


def _payload(**overrides) -> dict:
    payload = {
        "amount_gbp": 25.0,
        "timestamp": "2025-03-01T11:00:00",
        "account_open_date": "2020-01-01",
        "cop_result": "match",
        "is_new_payee": 0,
        "on_beneficiary_list": 1,
        "prior_payments_to_payee": 4,
        "customer_median_amount": 30.0,
        "customer_amount_std": 10.0,
        "customer_prior_txn_count": 12,
        "txn_count_1h": 0,
        "txn_count_24h": 1,
        "txn_count_7d": 4,
        "amount_sum_24h": 20.0,
        "days_since_prev_txn": 1.0,
        "payee_prior_payers": 2,
        "max_name_similarity": 0.2,
        "is_micro_business": 0,
        "is_known_biller": 1,
        "balance_before_gbp": 1500.0,
    }
    payload.update(overrides)
    return payload


def test_input_requires_the_contract_fields():
    with pytest.raises(ValueError, match="missing fields"):
        input_fn(json.dumps({"amount_gbp": 10}))


def test_hold_and_allow_follow_the_calibrated_threshold():
    allowed = predict_fn(_payload(cop_result="match"), _runtime())
    held = predict_fn(_payload(cop_result="no_match", is_new_payee=1, is_known_biller=0), _runtime())

    assert allowed["decision"] == "allow"
    assert allowed["band"] == "allow"
    assert allowed["warning"] is None
    assert 0.0 <= allowed["score"] <= 1.0

    assert held["decision"] == "hold"
    assert held["band"] == "hold"
    assert held["warning"]
    assert "paused" in held["warning"].lower() or "check" in held["warning"].lower()
    assert held["reasons"]
    assert held["reasons"][0]["feature"] in FEATURE_COLUMNS
    assert held["reasons"][0]["text"]
    assert set(held["features"]) == set(FEATURE_COLUMNS)


def test_warn_band_stays_an_allow_with_a_warning():
    scored = predict_fn(_payload(cop_result="no_match"), _runtime(t_warn=0.3, t_hold=0.95))
    assert scored["band"] == "warn"
    assert scored["decision"] == "allow"
    assert scored["warning"]
    body, content_type = output_fn(scored, "application/json")
    assert content_type == "application/json"
    assert json.loads(body)["decision"] == "allow"


def test_reason_text_mentions_confirmation_of_payee():
    text = describe_reason("cop_no_match", 1.0, "increases_risk")
    assert "Confirmation of Payee" in text
    assert len(REQUIRED_FIELDS) >= 15
