"""SageMaker Model Monitor data-capture envelope.

Serverless endpoints cannot turn on DataCaptureConfig. The scoring Lambda
writes this same JSON line to S3 so a later Model Monitor job, or the drift
Lambda, can read the request and the response.
"""

from __future__ import annotations

import json


def build_capture_record(
    *,
    request_body: str,
    response_body: str,
    event_id: str,
    inference_time: str,
) -> dict:
    return {
        "captureData": {
            "endpointInput": {
                "observedContentType": "application/json",
                "mode": "INPUT",
                "data": request_body,
                "encoding": "JSON",
            },
            "endpointOutput": {
                "observedContentType": "application/json",
                "mode": "OUTPUT",
                "data": response_body,
                "encoding": "JSON",
            },
        },
        "eventMetadata": {
            "eventId": event_id,
            "inferenceTime": inference_time,
        },
        "eventVersion": "0",
    }


def features_from_capture_line(line: str) -> dict | None:
    """Pull the feature dict the endpoint echoed, if the line is one we wrote."""
    try:
        record = json.loads(line)
        data = record["captureData"]["endpointOutput"]["data"]
        if isinstance(data, str):
            data = json.loads(data)
        features = data.get("features")
    except (json.JSONDecodeError, KeyError, TypeError, AttributeError):
        return None
    if not isinstance(features, dict):
        return None
    return features
