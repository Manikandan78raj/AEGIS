"""Tier 0 Baseline: Static threshold failure alerting for AEGIS.

Enforces Rule 5 (The Baseline Ladder). Evaluates static rules
(memory > 85%, restarts > 0, CPU throttling > 50%, error rate > 5%).
"""

from features.schemas import ServiceFeatureVector
from training.forecaster.base import BaseForecaster, ForecasterPrediction


class StaticThresholdForecaster(BaseForecaster):
    """Rule-based static threshold alert baseline (Tier 0)."""

    def __init__(
        self,
        memory_percent_threshold: float = 85.0,
        restart_count_threshold: int = 1,
        cpu_throttling_threshold: float = 0.50,
        error_rate_threshold: float = 0.05,
        horizon_seconds: float = 600.0,
    ) -> None:
        """Initialize static threshold forecaster."""
        super().__init__(
            model_name="static_threshold_baseline",
            model_tier="tier0_static",
            horizon_seconds=horizon_seconds,
            alert_threshold=0.50,
        )
        self.memory_percent_threshold = memory_percent_threshold
        self.restart_count_threshold = restart_count_threshold
        self.cpu_throttling_threshold = cpu_throttling_threshold
        self.error_rate_threshold = error_rate_threshold

    def predict_vector(self, vector: ServiceFeatureVector) -> ForecasterPrediction:
        """Evaluate static threshold conditions."""
        reasons = []

        if vector.memory_percent >= self.memory_percent_threshold:
            reasons.append(
                f"Memory usage ({vector.memory_percent:.1f}%) >= threshold ({self.memory_percent_threshold:.1f}%)"
            )

        if vector.restart_count >= self.restart_count_threshold:
            reasons.append(
                f"Restart count ({vector.restart_count}) >= threshold ({self.restart_count_threshold})"
            )

        if vector.cpu_throttling_ratio >= self.cpu_throttling_threshold:
            reasons.append(
                f"CPU throttling ({vector.cpu_throttling_ratio:.1%}) >= threshold ({self.cpu_throttling_threshold:.1%})"
            )

        if vector.error_rate >= self.error_rate_threshold:
            reasons.append(
                f"Error rate ({vector.error_rate:.1%}) >= threshold ({self.error_rate_threshold:.1%})"
            )

        is_alert = len(reasons) > 0
        risk_score = 1.0 if is_alert else 0.0
        # For static thresholds, if breached, the failure is occurring now (time_to_failure = 0)
        time_to_failure = 0.0 if is_alert else None
        alert_reason = "; ".join(reasons) if reasons else "All metrics within normal bounds"

        return ForecasterPrediction(
            service=vector.service,
            timestamp=vector.timestamp,
            risk_score=risk_score,
            is_alert=is_alert,
            predicted_time_to_failure_seconds=time_to_failure,
            alert_reason=alert_reason,
            model_name=self.model_name,
            model_tier=self.model_tier,
        )
