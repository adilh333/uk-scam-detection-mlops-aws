"""UK APP scam scoring, ported from the research model.

The generator, point-in-time features, LightGBM training, metrics, and
plain-English reason text come from Adil Hussain's
https://github.com/adilh333/uk-app-scam-detection. This repository wraps that
model in a SageMaker pipeline, registry, and monitoring loop.
"""

__version__ = "0.1.0"
