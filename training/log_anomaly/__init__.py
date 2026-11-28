"""Log Anomaly Detection package for AEGIS (Model 2).

Combines Drain3 template extraction with Isolation Forest count-vector baselines
and semantic novel error template detection.
"""

from training.log_anomaly.base import BaseLogAnomalyDetector, LogAnomalyPrediction
from training.log_anomaly.count_vector import (
    IsolationForestLogDetector,
    PCALogDetector,
    TemplateCountVectorizer,
)
from training.log_anomaly.hybrid import HybridLogAnomalyDetector
from training.log_anomaly.novel_template import NovelTemplateDetector

__all__ = [
    "BaseLogAnomalyDetector",
    "LogAnomalyPrediction",
    "TemplateCountVectorizer",
    "IsolationForestLogDetector",
    "PCALogDetector",
    "NovelTemplateDetector",
    "HybridLogAnomalyDetector",
]
