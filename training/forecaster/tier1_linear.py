"""Tier 1 Baseline: Linear trend extrapolation (predict_linear) for AEGIS.

Enforces Rule 5 (The Baseline Ladder). Extrapolates memory growth using
OLS slope to forecast the exact lead time until container memory breach.
"""

from features.schemas import ServiceFeatureVector
from training.forecaster.base import BaseForecaster, ForecasterPrediction


class LinearExtrapolationForecaster(BaseForecaster):
    """Linear trend extrapolation forecaster baseline (Tier 1)."""

    def __init__(
        self,
        horizon_seconds: float = 600.0,
        alert_threshold: float = 0.50,
        min_positive_slope_mib_per_min: float = 0.10,
    ) -> None:
        """Initialize linear extrapolation forecaster."""
        super().__init__(
            model_name="linear_extrapolation_baseline",
            model_tier="tier1_linear",
            horizon_seconds=horizon_seconds,
            alert_threshold=alert_threshold,
        )
        self.min_positive_slope_mib_per_min = min_positive_slope_mib_per_min

    def predict_vector(self, vector: ServiceFeatureVector) -> ForecasterPrediction:
        """Project metric trends to estimate time-to-failure."""
        reasons = []
        predicted_time_to_failure: float | None = None
        risk_score = 0.0

        # 1. Immediate failure conditions
        if vector.restart_count > 0:
            reasons.append(f"Container has {vector.restart_count} restart(s)")
            risk_score = max(risk_score, 0.90)
            predicted_time_to_failure = 0.0

        if vector.memory_percent >= 98.0:
            reasons.append(f"Memory utilization critical ({vector.memory_percent:.1f}%)")
            risk_score = 1.0
            predicted_time_to_failure = 0.0

        # 2. Linear Memory Slope Extrapolation (predict_linear)
        # If memory is growing and has a limit, project time to hit 100% limit
        if (
            vector.memory_slope_bytes_per_sec > 0
            and vector.memory_slope_mib_per_min >= self.min_positive_slope_mib_per_min
            and vector.memory_limit_bytes > 0
            and vector.memory_percent < 98.0
        ):
            remaining_bytes = max(0.0, vector.memory_limit_bytes - vector.memory_working_set_bytes)
            time_to_breach = remaining_bytes / vector.memory_slope_bytes_per_sec

            if time_to_breach <= self.horizon_seconds:
                # Proportional risk score: 1.0 at 0s, 0.5 at horizon
                urgency = 1.0 - (time_to_breach / self.horizon_seconds) * 0.5
                risk_score = max(risk_score, float(urgency))
                predicted_time_to_failure = float(round(time_to_breach, 1))
                limit_mib = vector.memory_limit_bytes / (1024 * 1024)
                reasons.append(
                    f"Memory slope (+{vector.memory_slope_mib_per_min:.2f} MiB/min) "
                    f"projected to breach {limit_mib:.0f} MiB limit in {time_to_breach:.0f}s"
                )

        # 3. CPU Throttling and Error rate saturation
        if vector.cpu_throttling_ratio >= 0.50:
            reasons.append(f"Severe CPU throttling ({vector.cpu_throttling_ratio:.1%})")
            risk_score = max(risk_score, 0.60)

        if vector.error_rate >= 0.05:
            reasons.append(f"Elevated error rate ({vector.error_rate:.1%})")
            risk_score = max(risk_score, 0.70)

        # If no breach projected within horizon
        if not reasons:
            # Baseline background risk based on current memory level
            risk_score = min(0.40, vector.memory_percent / 250.0)
            alert_reason = "Linear trend indicates metrics stable within horizon"
        else:
            alert_reason = "; ".join(reasons)

        is_alert = risk_score >= self.alert_threshold

        return ForecasterPrediction(
            service=vector.service,
            timestamp=vector.timestamp,
            risk_score=float(round(risk_score, 3)),
            is_alert=is_alert,
            predicted_time_to_failure_seconds=predicted_time_to_failure,
            alert_reason=alert_reason,
            model_name=self.model_name,
            model_tier=self.model_tier,
        )
