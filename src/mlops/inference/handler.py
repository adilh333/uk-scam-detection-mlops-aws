"""SageMaker inference script: score, hold/allow, and top TreeSHAP reasons.

Contributions come from LightGBM ``pred_contrib``, which is TreeSHAP for this
model. Reason text is the ported ``reasons_from_shap`` copy. The ``shap``
package is not installed in the endpoint image.

``decision`` is hold or allow, using the calibration-window 0.5% FPR threshold.
``band`` keeps the research project's allow / warn / hold policy. A warn still
returns ``decision=allow`` and a plain-English warning the channel can show.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from appfraud.config import FEATURE_COLUMNS
from appfraud.data.features import derive_model_features
from appfraud.model.evaluate import decide
from appfraud.model.explain import reasons_from_shap
from appfraud.scoring import Runtime, load_runtime
from appfraud.warnings.generate import build_warning
from mlops.config import REASON_LIMIT
from mlops.inference.contract import REQUIRED_FIELDS


def model_fn(model_dir: str) -> Runtime:
    return load_runtime(Path(model_dir))


def input_fn(request_body: str, content_type: str = "application/json") -> dict:
    if content_type.split(";")[0].strip().lower() not in {"application/json", "text/json"}:
        raise ValueError(f"unsupported content type: {content_type}")
    if not request_body:
        raise ValueError("empty request body")
    payload = json.loads(request_body)
    if not isinstance(payload, dict):
        raise ValueError("request JSON must be an object")
    missing = [field for field in REQUIRED_FIELDS if field not in payload]
    if missing:
        raise ValueError(f"missing fields: {missing}")
    return payload


def _contributions(runtime: Runtime, matrix: pd.DataFrame) -> np.ndarray:
    contrib = runtime.model.booster_.predict(matrix, pred_contrib=True)
    array = np.asarray(contrib, dtype=float)
    if array.ndim != 2 or array.shape[1] != len(runtime.feature_columns) + 1:
        raise ValueError(f"unexpected contribution shape {array.shape}")
    return array[0, :-1]


def predict_fn(data: dict, runtime: Runtime) -> dict:
    frame = derive_model_features(pd.DataFrame([data]))
    matrix = frame.loc[:, runtime.feature_columns].astype(float)
    raw = float(runtime.model.predict_proba(matrix)[:, 1][0])
    score = float(np.clip(runtime.calibrator.predict(np.array([raw]))[0], 0.0, 1.0))
    band = str(decide(np.array([score]), runtime.t_warn, runtime.t_hold)[0])
    decision = "hold" if band == "hold" else "allow"
    reasons = reasons_from_shap(
        list(runtime.feature_columns),
        _contributions(runtime, matrix),
        frame.iloc[0],
        limit=REASON_LIMIT,
    )
    typology = confidence = None
    if band != "allow" and runtime.typology_model is not None and runtime.typology_scaler is not None:
        transformed = runtime.typology_scaler.transform(matrix)
        probabilities = runtime.typology_model.predict_proba(transformed)[0]
        index = int(np.argmax(probabilities))
        typology = str(runtime.typology_model.classes_[index])
        confidence = float(probabilities[index])
    warning, warning_source = build_warning(
        decision=band,
        reasons=reasons,
        amount_gbp=float(data["amount_gbp"]),
        suggested_typology=typology,
        typology_confidence=confidence,
    )
    features = {column: float(frame.iloc[0][column]) for column in FEATURE_COLUMNS}
    return {
        "score": score,
        "raw_score": raw,
        "decision": decision,
        "band": band,
        "threshold_hold": float(runtime.t_hold),
        "threshold_warn": float(runtime.t_warn),
        "model_version": runtime.model_version,
        "reasons": reasons,
        "warning": warning,
        "warning_source": warning_source,
        "features": features,
    }


def output_fn(prediction: dict, accept: str = "application/json") -> tuple[str, str]:
    if accept.split(";")[0].strip().lower() not in {"application/json", "text/json", "*/*"}:
        raise ValueError(f"unsupported accept type: {accept}")
    return json.dumps(prediction), "application/json"
