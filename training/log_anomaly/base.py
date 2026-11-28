"""Base interfaces and prediction schemas for AEGIS Log Anomaly Detection."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from features.schemas import ServiceLogEvent


@dataclass
class LogAnomalyPrediction:
    """Standardized output schema for Log Anomaly Detection."""

    service: str
    timestamp: float
    anomaly_score: float  # In [0.0, 1.0], 0.0 = nominal, 1.0 = severe anomaly
    is_anomaly: bool  # True when anomaly_score >= threshold
    novel_templates: list[str] = field(default_factory=list)
    top_contributing_templates: list[str] = field(default_factory=list)
    explanation: str = ""
    model_name: str = "log_anomaly_detector"
    model_tier: str = "isolation_forest"

    def to_dict(self) -> dict[str, Any]:
        """Convert prediction to dictionary."""
        return {
            "service": self.service,
            "timestamp": self.timestamp,
            "anomaly_score": self.anomaly_score,
            "is_anomaly": self.is_anomaly,
            "novel_templates": self.novel_templates,
            "top_contributing_templates": self.top_contributing_templates,
            "explanation": self.explanation,
            "model_name": self.model_name,
            "model_tier": self.model_tier,
        }


class BaseLogAnomalyDetector(ABC):
    """Abstract interface for all Log Anomaly Detectors in AEGIS."""

    def __init__(
        self,
        model_name: str,
        model_tier: str,
        anomaly_threshold: float = 0.60,
    ) -> None:
        """Initialize the base log anomaly detector.

        Args:
            model_name: Identifier for model instance.
            model_tier: Architectural tier ('count_pca', 'isolation_forest', 'hybrid').
            anomaly_threshold: Score at or above which an anomaly alert fires.
        """
        self.model_name = model_name
        self.model_tier = model_tier
        self.anomaly_threshold = anomaly_threshold

    @abstractmethod
    def score_events(
        self,
        service: str,
        timestamp: float,
        events: list[ServiceLogEvent],
    ) -> LogAnomalyPrediction:
        """Score a window of log events for a service.

        Args:
            service: Target service name.
            timestamp: Time window reference.
            events: List of raw ServiceLogEvents.

        Returns:
            LogAnomalyPrediction object.
        """
        pass
