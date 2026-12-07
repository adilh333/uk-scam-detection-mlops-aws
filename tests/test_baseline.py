import pandas as pd

from appfraud.config import FEATURE_COLUMNS
from mlops.monitoring.baseline import build_baseline
from mlops.monitoring.capture import build_capture_record, features_from_capture_line
from mlops.monitoring.drift import violations_for_rows


def _frame(value: float, n: int = 40) -> pd.DataFrame:
    return pd.DataFrame({column: [value] * n for column in FEATURE_COLUMNS})


def test_baseline_covers_every_model_feature():
    statistics, constraints = build_baseline(_frame(1.0))
    assert statistics["dataset"]["item_count"] == 40
    assert {feature["name"] for feature in statistics["features"]} == set(FEATURE_COLUMNS)
    assert constraints["monitoring_config"]["emit_metrics"] == "Enabled"
    amount = next(feature for feature in statistics["features"] if feature["name"] == "log_amount")
    assert amount["numerical_statistics"]["mean"] == 1.0
    assert amount["numerical_statistics"]["common"]["num_missing"] == 0


def test_identical_batch_has_no_violations_and_a_shift_does():
    statistics, constraints = build_baseline(_frame(0.0))
    quiet = [{column: 0.0 for column in FEATURE_COLUMNS} for _ in range(30)]
    assert violations_for_rows(quiet, statistics, constraints, min_batch=30) == []

    shifted = [dict(row, log_amount=50.0) for row in quiet]
    found = violations_for_rows(shifted, statistics, constraints, min_batch=30)
    checks = {(item["feature"], item["check"]) for item in found}
    assert ("log_amount", "mean_shift") in checks


def test_short_batch_does_not_alarm():
    statistics, constraints = build_baseline(_frame(0.0))
    wild = [{column: 100.0 for column in FEATURE_COLUMNS}]
    assert violations_for_rows(wild, statistics, constraints, min_batch=30) == []


def test_capture_round_trip_keeps_features():
    response = {"features": {"log_amount": 1.5}, "decision": "allow"}
    import json

    record = build_capture_record(
        request_body="{}",
        response_body=json.dumps(response),
        event_id="abc",
        inference_time="2026-01-01T00:00:00Z",
    )
    assert record["captureData"]["endpointInput"]["mode"] == "INPUT"
    assert features_from_capture_line(json.dumps(record)) == {"log_amount": 1.5}
    assert features_from_capture_line("not-json") is None
