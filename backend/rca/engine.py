"""End-to-end Root Cause Analysis Engine fusing ML predictions, log anomalies, and topology."""

from dataclasses import dataclass, field
from typing import Any

from backend.rca.pagerank import PersonalizedPageRankLocator
from backend.rca.topology import build_boutique_dependency_graph
from features.schemas import ServiceFeatureVector
from training.forecaster.base import ForecasterPrediction
from training.log_anomaly.base import LogAnomalyPrediction


@dataclass
class RCAResult:
    """Diagnostic outcome of Root Cause Localization."""

    timestamp: float
    top_root_cause: str
    confidence: float  # Value in [0.0, 1.0] representing localization margin
    ranked_candidates: list[tuple[str, float]]  # (service, score) sorted descending
    symptom_services: list[str] = field(default_factory=list)
    evidence: dict[str, list[str]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert result to dictionary."""
        return {
            "timestamp": self.timestamp,
            "top_root_cause": self.top_root_cause,
            "confidence": self.confidence,
            "ranked_candidates": self.ranked_candidates,
            "symptom_services": self.symptom_services,
            "evidence": self.evidence,
        }


class RootCauseAnalysisEngine:
    """Fuses Model 1 (Forecaster), Model 2 (Log Anomaly), and topology to pinpoint root causes."""

    def __init__(
        self,
        forecaster_weight: float = 0.40,
        log_anomaly_weight: float = 0.35,
        resource_stress_weight: float = 0.25,
        alpha: float = 0.85,
    ) -> None:
        """Initialize RCA engine with configurable fusion weights."""
        self.forecaster_weight = forecaster_weight
        self.log_anomaly_weight = log_anomaly_weight
        self.resource_stress_weight = resource_stress_weight

        self.graph = build_boutique_dependency_graph()
        self.locator = PersonalizedPageRankLocator(graph=self.graph, alpha=alpha)

    def analyze_incident_window(
        self,
        timestamp: float,
        feature_vectors: list[ServiceFeatureVector],
        forecaster_predictions: list[ForecasterPrediction] | None = None,
        log_predictions: list[LogAnomalyPrediction] | None = None,
    ) -> RCAResult:
        """Execute root cause localization over a cluster time window.

        Args:
            timestamp: Incident analysis timestamp.
            feature_vectors: List of ServiceFeatureVectors for the window.
            forecaster_predictions: Optional Model 1 failure risk predictions.
            log_predictions: Optional Model 2 log anomaly predictions.

        Returns:
            RCAResult containing ranked root causes and diagnostic evidence.
        """
        forecaster_map: dict[str, float] = {}
        if forecaster_predictions:
            for fp in forecaster_predictions:
                forecaster_map[fp.service] = float(fp.risk_score)

        log_anomaly_map: dict[str, float] = {}
        log_evidence_map: dict[str, list[str]] = {}
        if log_predictions:
            for lp in log_predictions:
                log_anomaly_map[lp.service] = float(lp.anomaly_score)
                if lp.novel_templates:
                    log_evidence_map[lp.service] = [
                        f"Novel template: {t}" for t in lp.novel_templates
                    ]

        priors: dict[str, float] = {}
        evidence: dict[str, list[str]] = {}
        symptoms: list[str] = []

        edge_weights: dict[tuple[str, str], float] = {}

        for fv in feature_vectors:
            svc = fv.service
            ev_list: list[str] = []

            # 1. Resource stress scoring
            res_score = 0.0
            if fv.memory_percent >= 85.0:
                res_score += 0.50
                ev_list.append(f"Memory critical: {fv.memory_percent:.1f}% limit")
            if fv.restart_count > 0:
                res_score += 0.40
                ev_list.append(f"Pod restarts observed: {fv.restart_count}")
            if fv.cpu_throttling_ratio >= 0.50:
                res_score += 0.30
                ev_list.append(f"Severe CPU throttling: {fv.cpu_throttling_ratio:.1%}")
            if fv.memory_slope_bytes_per_sec > 100_000:
                res_score += 0.30
                ev_list.append(f"Rapid memory leak: {fv.memory_slope_mib_per_min:.1f} MiB/min")

            res_score = min(1.0, res_score)

            # 2. Forecaster risk score
            f_score = forecaster_map.get(svc, 0.0)
            if f_score >= 0.50:
                ev_list.append(f"Forecaster alert: risk_score={f_score:.2f}")

            # 3. Log anomaly score
            l_score = log_anomaly_map.get(svc, 0.0)
            if l_score >= 0.50:
                ev_list.append(f"Log anomaly alert: score={l_score:.2f}")
            if svc in log_evidence_map:
                ev_list.extend(log_evidence_map[svc])

            # Downstream symptom tracking (caller latency & error rate)
            if fv.error_rate >= 0.05 or fv.p95_latency_ms >= 500.0:
                symptoms.append(svc)
                ev_list.append(
                    f"High symptom degradation: error_rate={fv.error_rate:.1%}, p95={fv.p95_latency_ms:.0f}ms"
                )

            # Fused prior weight
            prior_val = (
                self.forecaster_weight * f_score
                + self.log_anomaly_weight * l_score
                + self.resource_stress_weight * res_score
            )

            priors[svc] = max(1e-4, prior_val)
            if ev_list:
                evidence[svc] = ev_list

        # Dynamically scale edge weights if caller and callee both show latency/errors
        for caller, callee in self.graph.edges():
            w = 1.0
            if caller in symptoms:
                w += 1.5
            if priors.get(callee, 0.0) >= 0.30:
                w += 2.0
            edge_weights[(caller, callee)] = w

        # Run Personalized PageRank
        ranked_candidates = self.locator.locate_root_cause(priors, edge_weights)

        top_svc = ranked_candidates[0][0] if ranked_candidates else "unknown"
        top_score = ranked_candidates[0][1] if ranked_candidates else 0.0
        second_score = ranked_candidates[1][1] if len(ranked_candidates) > 1 else 0.0

        # Confidence: normalized margin between rank 1 and rank 2
        confidence = float(min(1.0, max(0.0, (top_score - second_score) / (top_score + 1e-6))))

        return RCAResult(
            timestamp=timestamp,
            top_root_cause=top_svc,
            confidence=confidence,
            ranked_candidates=ranked_candidates,
            symptom_services=list(set(symptoms)),
            evidence=evidence,
        )
