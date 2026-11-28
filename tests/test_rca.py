"""Unit tests for AEGIS Root Cause Analysis (RCA) Engine and PageRank Locator."""

import pytest

from backend.rca.engine import RootCauseAnalysisEngine
from backend.rca.eval import RCAEvaluator
from backend.rca.pagerank import PersonalizedPageRankLocator
from backend.rca.topology import (
    BOUTIQUE_SERVICES,
    build_boutique_dependency_graph,
    get_reversed_dependency_graph,
)
from features.schemas import ServiceFeatureVector
from training.forecaster.base import ForecasterPrediction
from training.log_anomaly.base import LogAnomalyPrediction


def test_topology_graph_structure():
    """Verify Online Boutique dependency graph construction and edges."""
    g = build_boutique_dependency_graph()
    assert len(g.nodes()) == len(BOUTIQUE_SERVICES)
    assert g.has_edge("frontend", "checkoutservice")
    assert g.has_edge("frontend", "cartservice")
    assert g.has_edge("checkoutservice", "paymentservice")
    assert not g.has_edge("paymentservice", "frontend")

    rev_g = get_reversed_dependency_graph(g)
    assert rev_g.has_edge("checkoutservice", "frontend")
    assert rev_g.has_edge("paymentservice", "checkoutservice")


def test_pagerank_locator_uniform_prior():
    """Verify PersonalizedPageRankLocator with uniform priors sums to 1.0."""
    locator = PersonalizedPageRankLocator()
    rankings = locator.locate_root_cause(personalization={})

    assert len(rankings) == len(BOUTIQUE_SERVICES)
    scores = [score for _, score in rankings]
    assert pytest.approx(sum(scores), abs=1e-4) == 1.0


def test_pagerank_localizes_downstream_root_cause():
    """Verify PageRank prioritizes downstream bottleneck services under cascading load."""
    locator = PersonalizedPageRankLocator()

    # Simulate symptoms observed on frontend and checkout, with failure prior on cartservice
    priors = {
        "frontend": 0.30,
        "checkoutservice": 0.40,
        "cartservice": 0.85,
    }

    rankings = locator.locate_root_cause(personalization=priors)
    top_svc, top_score = rankings[0]

    assert top_svc == "cartservice"
    assert top_score > rankings[1][1]


def test_rca_engine_fused_analysis():
    """Verify RootCauseAnalysisEngine pinpoints root cause fusing ML predictions and resource stress."""
    engine = RootCauseAnalysisEngine()
    ts = 1700000000.0

    # Frontend and Checkout show high symptoms; cartservice has memory leak
    feature_vectors = [
        ServiceFeatureVector(
            timestamp=ts,
            service="frontend",
            window_duration_seconds=300.0,
            memory_working_set_bytes=100 * 1024 * 1024,
            memory_limit_bytes=250 * 1024 * 1024,
            memory_percent=40.0,
            memory_slope_bytes_per_sec=0.0,
            memory_slope_mib_per_min=0.0,
            cpu_usage_cores=0.15,
            cpu_throttling_ratio=0.0,
            restart_count=0,
            request_rate=25.0,
            error_rate=0.15,
            p95_latency_ms=650.0,
            seconds_since_last_deploy=3600.0,
        ),
        ServiceFeatureVector(
            timestamp=ts,
            service="checkoutservice",
            window_duration_seconds=300.0,
            memory_working_set_bytes=110 * 1024 * 1024,
            memory_limit_bytes=250 * 1024 * 1024,
            memory_percent=44.0,
            memory_slope_bytes_per_sec=0.0,
            memory_slope_mib_per_min=0.0,
            cpu_usage_cores=0.20,
            cpu_throttling_ratio=0.0,
            restart_count=0,
            request_rate=20.0,
            error_rate=0.20,
            p95_latency_ms=800.0,
            seconds_since_last_deploy=3600.0,
        ),
        ServiceFeatureVector(
            timestamp=ts,
            service="cartservice",
            window_duration_seconds=300.0,
            memory_working_set_bytes=235 * 1024 * 1024,
            memory_limit_bytes=250 * 1024 * 1024,
            memory_percent=94.0,
            memory_slope_bytes_per_sec=500_000.0,
            memory_slope_mib_per_min=28.6,
            cpu_usage_cores=0.35,
            cpu_throttling_ratio=0.10,
            restart_count=1,
            request_rate=15.0,
            error_rate=0.05,
            p95_latency_ms=45.0,
            seconds_since_last_deploy=3600.0,
        ),
    ]

    forecaster_preds = [
        ForecasterPrediction(
            service="cartservice",
            timestamp=ts,
            risk_score=0.95,
            is_alert=True,
            predicted_time_to_failure_seconds=35.0,
            alert_reason="memory leak near limit",
            model_name="xgb",
            model_tier="tier2_xgboost",
        )
    ]

    log_preds = [
        LogAnomalyPrediction(
            service="cartservice",
            timestamp=ts,
            anomaly_score=0.88,
            is_anomaly=True,
            novel_templates=["fatal: OutOfMemory allocating thread pool"],
            top_contributing_templates=[],
            explanation="Novel error signature",
            model_name="hybrid",
            model_tier="hybrid_drain_iforest",
        )
    ]

    result = engine.analyze_incident_window(
        timestamp=ts,
        feature_vectors=feature_vectors,
        forecaster_predictions=forecaster_preds,
        log_predictions=log_preds,
    )

    assert result.top_root_cause == "cartservice"
    assert result.confidence > 0.0
    assert "cartservice" in result.evidence
    assert any("Memory critical" in e for e in result.evidence["cartservice"])
    assert "frontend" in result.symptom_services
    assert "checkoutservice" in result.symptom_services


def test_rca_evaluator_metrics():
    """Verify RCAEval benchmark calculations (Top-1, Top-3, Top-5, and MRR)."""
    evaluator = RCAEvaluator()

    ground_truth = ["cartservice", "paymentservice", "currencyservice"]
    ranked_predictions = [
        ["cartservice", "checkoutservice", "frontend"],  # Rank 1 hit
        ["checkoutservice", "paymentservice", "frontend"],  # Rank 2 hit
        ["frontend", "checkoutservice", "currencyservice"],  # Rank 3 hit
    ]
    durations = [12.0, 15.0, 14.0]

    report = evaluator.evaluate(ground_truth, ranked_predictions, durations_ms=durations)

    assert report.num_incidents == 3
    assert pytest.approx(report.top1_accuracy) == 1.0 / 3.0
    assert pytest.approx(report.top3_accuracy) == 1.0  # All 3 were in top 3
    assert pytest.approx(report.top5_accuracy) == 1.0
    # MRR: (1/1 + 1/2 + 1/3) / 3 = (1.0 + 0.5 + 0.3333) / 3 = 1.8333 / 3 = 0.6111
    assert pytest.approx(report.mean_reciprocal_rank, abs=1e-3) == 0.6111
    assert pytest.approx(report.avg_duration_ms) == 13.66666


def test_rca_evaluator_empty():
    """Verify RCAEvaluator handles empty prediction sets safely."""
    evaluator = RCAEvaluator()
    report = evaluator.evaluate([], [])
    assert report.num_incidents == 0
    assert report.top1_accuracy == 0.0
    assert report.mean_reciprocal_rank == 0.0
