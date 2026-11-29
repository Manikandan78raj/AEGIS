"""Remediation Recommender mapping RCA outcomes and fault signatures to safe actions."""

from backend.rca.engine import RCAResult
from backend.remediation.actions import RemediationAction, RemediationActionType
from features.schemas import ServiceFeatureVector
from training.forecaster.base import ForecasterPrediction
from training.log_anomaly.base import LogAnomalyPrediction


class RemediationRecommender:
    """Recommends safe remediation actions based on localized root cause and telemetry."""

    def __init__(
        self,
        confidence_threshold: float = 0.15,
        recent_deploy_window_seconds: float = 600.0,
        memory_alert_percent: float = 85.0,
        cpu_throttling_threshold: float = 0.40,
    ) -> None:
        """Initialize recommender with empirical threshold policies (ADR-005)."""
        self.confidence_threshold = confidence_threshold
        self.recent_deploy_window_seconds = recent_deploy_window_seconds
        self.memory_alert_percent = memory_alert_percent
        self.cpu_throttling_threshold = cpu_throttling_threshold

    def recommend_action(
        self,
        rca_result: RCAResult,
        root_cause_features: ServiceFeatureVector | None = None,
        forecaster_prediction: ForecasterPrediction | None = None,
        log_prediction: LogAnomalyPrediction | None = None,
        current_replicas: int = 1,
    ) -> RemediationAction:
        """Recommend a verified safe remediation action for the incident.

        Args:
            rca_result: Outcome from Root Cause Analysis Engine.
            root_cause_features: Feature vector of the identified root cause service.
            forecaster_prediction: Forecaster prediction for the root cause service.
            log_prediction: Log anomaly prediction for the root cause service.
            current_replicas: Active replica count for the target deployment.

        Returns:
            RemediationAction.
        """
        target_service = rca_result.top_root_cause

        # Policy 1: Low localization confidence or unknown service -> Safe No-Op
        if target_service == "unknown" or rca_result.confidence < self.confidence_threshold:
            return RemediationAction(
                action_type=RemediationActionType.NO_OP,
                service=target_service,
                reason=(
                    f"RCA localization confidence ({rca_result.confidence:.2f}) below threshold "
                    f"({self.confidence_threshold:.2f}); holding automated intervention"
                ),
                expected_impact="No cluster changes executed; awaiting manual human diagnosis",
            )

        # Policy 2: Bad recent deployment -> Rollback deployment
        if (
            root_cause_features
            and root_cause_features.seconds_since_last_deploy <= self.recent_deploy_window_seconds
        ):
            is_failing = (
                root_cause_features.error_rate >= 0.05
                or (forecaster_prediction and forecaster_prediction.is_alert)
                or (log_prediction and log_prediction.is_anomaly)
            )
            if is_failing:
                return RemediationAction(
                    action_type=RemediationActionType.ROLLBACK_DEPLOYMENT,
                    service=target_service,
                    reason=(
                        f"Deployment of '{target_service}' occurred {root_cause_features.seconds_since_last_deploy:.0f}s ago "
                        f"(within {self.recent_deploy_window_seconds:.0f}s window) and correlated with incident onset"
                    ),
                    expected_impact=f"Rolls back {target_service} to previously stable image and configuration",
                )

        # Policy 3: Memory exhaustion or memory leak -> Rolling restart
        if root_cause_features and (
            root_cause_features.memory_percent >= self.memory_alert_percent
            or root_cause_features.memory_slope_bytes_per_sec > 100_000
            or root_cause_features.restart_count > 0
        ):
            return RemediationAction(
                action_type=RemediationActionType.RESTART_DEPLOYMENT,
                service=target_service,
                reason=(
                    f"Memory saturation ({root_cause_features.memory_percent:.1f}% of limit) or "
                    f"leak ({root_cause_features.memory_slope_mib_per_min:.1f} MiB/min) detected on {target_service}"
                ),
                expected_impact=f"Triggers zero-downtime rolling restart of {target_service} pods to clear working set memory",
            )

        # Policy 4: CPU throttling / traffic saturation -> Scale up deployment (+1 replica, max 5)
        if root_cause_features and (
            root_cause_features.cpu_throttling_ratio >= self.cpu_throttling_threshold
            or (
                root_cause_features.request_rate >= 50.0
                and root_cause_features.p95_latency_ms >= 500.0
            )
        ):
            target_reps = min(5, current_replicas + 1)
            return RemediationAction(
                action_type=RemediationActionType.SCALE_DEPLOYMENT,
                service=target_service,
                parameters={"replica_delta": 1, "target_replicas": target_reps},
                reason=(
                    f"High CPU throttling ({root_cause_features.cpu_throttling_ratio:.1%}) or latency saturation "
                    f"({root_cause_features.p95_latency_ms:.0f}ms) detected on {target_service}"
                ),
                expected_impact=f"Increases replica count from {current_replicas} to {target_reps} to distribute request load",
            )

        # Policy 5: Alert fired by Forecaster or Log Anomaly but without clear resource cause
        if (forecaster_prediction and forecaster_prediction.is_alert) or (
            log_prediction and log_prediction.is_anomaly
        ):
            return RemediationAction(
                action_type=RemediationActionType.RESTART_DEPLOYMENT,
                service=target_service,
                reason=f"Anomalous failure signals confirmed on {target_service}; cycling pods to restore service health",
                expected_impact=f"Rolling restart of {target_service}",
            )

        # Default fallback
        return RemediationAction(
            action_type=RemediationActionType.NO_OP,
            service=target_service,
            reason="Telemetry across root cause candidate remains within acceptable thresholds",
            expected_impact="No cluster changes executed",
        )
