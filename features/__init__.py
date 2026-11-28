"""AEGIS Features Library.

This package contains the shared feature engineering logic used by both the offline
dataset generation pipeline and the online real-time inference engine.

Sharing this library guarantees zero train/serve feature skew (Rule 7).
"""

from features.logs import LogFeatureExtractor, create_default_template_miner
from features.metrics import (
    compute_memory_percent,
    compute_memory_slope,
    compute_p95_from_histogram,
    summarize_metric_points,
)
from features.pipeline import FeaturePipeline
from features.schemas import (
    ServiceFeatureVector,
    ServiceLogEvent,
    ServiceMetricPoint,
)

__version__ = "0.1.0"

__all__ = [
    "ServiceMetricPoint",
    "ServiceLogEvent",
    "ServiceFeatureVector",
    "compute_memory_slope",
    "compute_memory_percent",
    "compute_p95_from_histogram",
    "summarize_metric_points",
    "LogFeatureExtractor",
    "create_default_template_miner",
    "FeaturePipeline",
]
