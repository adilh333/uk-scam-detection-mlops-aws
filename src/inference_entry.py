"""SageMaker inference entry point. Handlers must be defined on this module."""

from mlops.inference.handler import input_fn, model_fn, output_fn, predict_fn

__all__ = ["model_fn", "input_fn", "predict_fn", "output_fn"]
