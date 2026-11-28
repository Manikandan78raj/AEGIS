"""Abstract Base Class and prediction schemas for AEGIS Failure Forecasters."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import pandas as pd

from features.schemas import ServiceFeatureVector


@dataclass
class ForecasterPrediction:
    """Standardized prediction output for any Failure Forecaster model."""

    service: str
    timestamp: float
    risk_score: float  # Value between 0.0 (healthy) and 1.0 (imminent failure)
    is_alert: bool
    predicted_time_to_failure_seconds: float | None
    alert_reason: str
    model_name: str
    model_tier: str  # 'tier0_static', 'tier1_linear', 'tier2_xgboost', 'tier3_lstm'

    def to_dict(self) -> dict[str, Any]:
        """Convert prediction to dictionary."""
        return {
            "service": self.service,
            "timestamp": self.timestamp,
            "risk_score": self.risk_score,
            "is_alert": self.is_alert,
            "predicted_time_to_failure_seconds": self.predicted_time_to_failure_seconds,
            "alert_reason": self.alert_reason,
            "model_name": self.model_name,
            "model_tier": self.model_tier,
        }


class BaseForecaster(ABC):
    """Common interface for all Failure Forecaster tiers in AEGIS."""

    def __init__(
        self,
        model_name: str,
        model_tier: str,
        horizon_seconds: float = 600.0,
        alert_threshold: float = 0.50,
    ) -> None:
        """Initialize the forecaster.

        Args:
            model_name: Identifier for the model instance.
            model_tier: Architectural tier ('tier0_static', 'tier1_linear', etc.).
            horizon_seconds: Prediction lookahead horizon (default: 600s / 10m).
            alert_threshold: Risk score threshold that fires an active alert.
        """
        self.model_name = model_name
        self.model_tier = model_tier
        self.horizon_seconds = horizon_seconds
        self.alert_threshold = alert_threshold

    @abstractmethod
    def predict_vector(self, vector: ServiceFeatureVector) -> ForecasterPrediction:
        """Predict risk score and failure horizon for a single ServiceFeatureVector."""
        pass

    def predict_dataframe(self, df: pd.DataFrame) -> list[ForecasterPrediction]:
        """Predict over a DataFrame of feature vectors."""
        predictions = []
        for _, row in df.iterrows():
            vec = ServiceFeatureVector(
                timestamp=float(row["timestamp"]),
                service=str(row["service"]),
                window_duration_seconds=float(row.get("window_duration_seconds", 300.0)),
                memory_working_set_bytes=float(row["memory_working_set_bytes"]),
                memory_limit_bytes=float(row["memory_limit_bytes"]),
                memory_percent=float(row["memory_percent"]),
                memory_slope_bytes_per_sec=float(row["memory_slope_bytes_per_sec"]),
                memory_slope_mib_per_min=float(row["memory_slope_mib_per_min"]),
                cpu_usage_cores=float(row["cpu_usage_cores"]),
                cpu_throttling_ratio=float(row["cpu_throttling_ratio"]),
                restart_count=int(row["restart_count"]),
                request_rate=float(row["request_rate"]),
                error_rate=float(row["error_rate"]),
                p95_latency_ms=float(row["p95_latency_ms"]),
                seconds_since_last_deploy=float(row["seconds_since_last_deploy"]),
                log_line_count=int(row.get("log_line_count", 0)),
                log_error_count=int(row.get("log_error_count", 0)),
                log_error_ratio=float(row.get("log_error_ratio", 0.0)),
                unique_template_count=int(row.get("unique_template_count", 0)),
                new_template_count=int(row.get("new_template_count", 0)),
            )
            predictions.append(self.predict_vector(vec))
        return predictions
