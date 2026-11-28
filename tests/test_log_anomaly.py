"""Unit tests for Log Anomaly Detection in AEGIS (Model 2).

Tests count-vector mining, Isolation Forest and PCA baselines,
novel error template detection, and hybrid end-to-end scoring.
"""

from pathlib import Path

import numpy as np
import pytest

from features.schemas import ServiceLogEvent
from training.log_anomaly.count_vector import (
    IsolationForestLogDetector,
    PCALogDetector,
    TemplateCountVectorizer,
)
from training.log_anomaly.hybrid import HybridLogAnomalyDetector
from training.log_anomaly.novel_template import NovelTemplateDetector


@pytest.fixture
def sample_normal_events() -> list[ServiceLogEvent]:
    """Generate typical normal microservice log events."""
    base_ts = 1700000000.0
    return [
        ServiceLogEvent(
            timestamp=base_ts + 1.0,
            service="checkoutservice",
            severity="INFO",
            message="Handling order request for user 1024",
        ),
        ServiceLogEvent(
            timestamp=base_ts + 2.0,
            service="checkoutservice",
            severity="INFO",
            message="Handling order request for user 1025",
        ),
        ServiceLogEvent(
            timestamp=base_ts + 3.0,
            service="checkoutservice",
            severity="INFO",
            message="Cart retrieved successfully with 3 items",
        ),
        ServiceLogEvent(
            timestamp=base_ts + 4.0,
            service="checkoutservice",
            severity="INFO",
            message="Payment charge authorized: $45.00",
        ),
    ]


@pytest.fixture
def sample_error_events() -> list[ServiceLogEvent]:
    """Generate incident log events with novel fatal error signatures."""
    base_ts = 1700000000.0
    return [
        ServiceLogEvent(
            timestamp=base_ts + 1.0,
            service="checkoutservice",
            severity="ERROR",
            message="Payment service failed with connection timeout after 5000ms",
        ),
        ServiceLogEvent(
            timestamp=base_ts + 2.0,
            service="checkoutservice",
            severity="FATAL",
            message="Critical crash: NullPointerException in checkout pipeline",
        ),
        ServiceLogEvent(
            timestamp=base_ts + 3.0,
            service="checkoutservice",
            severity="ERROR",
            message="Payment service failed with connection timeout after 5000ms",
        ),
    ]


def test_template_count_vectorizer():
    """Verify vocabulary building and matrix transformations."""
    vec = TemplateCountVectorizer(normalize="ratio")
    windows = [
        [1, 2, 2, 3],
        [2, 3, 4],
        [1, 4],
    ]
    X = vec.fit_transform(windows)

    assert vec.is_fitted
    assert len(vec.vocabulary_) == 4  # Cluster IDs 1, 2, 3, 4
    assert X.shape == (3, 4)

    # Window 0 has 4 tokens: id 1 (1/4), id 2 (2/4), id 3 (1/4), id 4 (0)
    assert X[0, vec.vocabulary_[1]] == 0.25
    assert X[0, vec.vocabulary_[2]] == 0.50
    assert X[0, vec.vocabulary_[4]] == 0.0


def test_isolation_forest_detector_fit_and_score():
    """Verify Isolation Forest baseline scores normal clusters low and outliers high."""
    detector = IsolationForestLogDetector(n_estimators=50, random_state=42)

    # Train on 40 homogeneous normal distribution vectors
    rng = np.random.default_rng(42)
    normal_data = rng.normal(loc=0.5, scale=0.05, size=(40, 5))
    normal_data = np.clip(normal_data, 0.0, 1.0).astype(np.float32)

    detector.fit(normal_data)
    assert detector.is_trained

    # A sample similar to training data should have a low anomaly score
    normal_sample = np.array([0.5, 0.5, 0.5, 0.5, 0.5], dtype=np.float32)
    normal_score = detector.score_vector(normal_sample)
    assert normal_score < 0.60

    # A severe outlier sample should have an elevated anomaly score
    outlier_sample = np.array([10.0, 10.0, 10.0, 10.0, 10.0], dtype=np.float32)
    outlier_score = detector.score_vector(outlier_sample)
    assert outlier_score > normal_score


def test_pca_log_detector_reconstruction_error():
    """Verify PCA reconstruction error flags out-of-subspace anomalies."""
    pca_detector = PCALogDetector(n_components=2, random_state=42)

    # Train on correlated 2D subspace in 4D space
    rng = np.random.default_rng(42)
    u = rng.uniform(0.0, 1.0, size=(50, 2))
    normal_4d = np.hstack([u, u * 2.0]).astype(np.float32)

    pca_detector.fit(normal_4d)
    assert pca_detector.is_trained

    in_subspace = np.array([0.5, 0.5, 1.0, 1.0], dtype=np.float32)
    score_normal = pca_detector.score_vector(in_subspace)

    out_subspace = np.array([0.5, 0.5, -5.0, 5.0], dtype=np.float32)
    score_outlier = pca_detector.score_vector(out_subspace)

    assert score_outlier > score_normal


def test_novel_template_detector():
    """Verify semantic classification of novel error templates vs normal templates."""
    detector = NovelTemplateDetector()
    detector.register_normal_templates(
        "checkoutservice",
        [
            "Handling order request for user <NUM>",
            "Cart retrieved successfully",
        ],
    )

    # 1. Normal window with known templates
    known_events = [
        ServiceLogEvent(1.0, "checkoutservice", "INFO", "Handling order request for user 1"),
        ServiceLogEvent(2.0, "checkoutservice", "INFO", "Cart retrieved successfully"),
    ]
    known_results = [
        {"template_mined": "Handling order request for user <NUM>"},
        {"template_mined": "Cart retrieved successfully"},
    ]
    score_known, novel_known, _ = detector.evaluate_window_templates(
        "checkoutservice", known_events, known_results
    )
    assert score_known == 0.0
    assert len(novel_known) == 0

    # 2. Window with a novel benign template (e.g., config reload)
    benign_events = [
        ServiceLogEvent(3.0, "checkoutservice", "INFO", "Config cache reloaded"),
    ]
    benign_results = [{"template_mined": "Config cache reloaded"}]
    score_benign, novel_benign, _ = detector.evaluate_window_templates(
        "checkoutservice", benign_events, benign_results
    )
    assert 0.0 < score_benign <= 0.35
    assert len(novel_benign) == 1

    # 3. Window with a novel critical error template
    error_events = [
        ServiceLogEvent(4.0, "checkoutservice", "ERROR", "fatal: out of memory allocating buffer"),
    ]
    error_results = [{"template_mined": "fatal: out of memory allocating buffer"}]
    score_err, novel_err, _ = detector.evaluate_window_templates(
        "checkoutservice", error_events, error_results
    )
    assert score_err >= 0.70
    assert len(novel_err) == 1


def test_hybrid_detector_end_to_end(sample_normal_events, sample_error_events):
    """Verify HybridLogAnomalyDetector training, normal silent scoring, and error detection."""
    detector = HybridLogAnomalyDetector(anomaly_threshold=0.55)

    # Construct synthetic training normal windows
    normal_windows = [
        {"service": "checkoutservice", "events": sample_normal_events},
        {"service": "checkoutservice", "events": sample_normal_events},
        {"service": "checkoutservice", "events": sample_normal_events},
    ]

    detector.fit_windows(normal_windows)
    assert detector.is_trained

    # 1. Score normal events -> must be healthy
    normal_pred = detector.score_events("checkoutservice", 1700000010.0, sample_normal_events)
    assert not normal_pred.is_anomaly
    assert normal_pred.anomaly_score < 0.55
    assert normal_pred.model_tier == "hybrid_drain_iforest"

    # 2. Score error events with novel error messages -> must trigger anomaly
    error_pred = detector.score_events("checkoutservice", 1700000025.0, sample_error_events)
    assert error_pred.is_anomaly
    assert error_pred.anomaly_score >= 0.70
    assert len(error_pred.novel_templates) > 0
    assert len(error_pred.top_contributing_templates) > 0


def test_hybrid_detector_empty_events():
    """Verify empty window scoring produces zero-score non-anomaly."""
    detector = HybridLogAnomalyDetector()
    pred = detector.score_events("frontend", 1700000000.0, [])
    assert not pred.is_anomaly
    assert pred.anomaly_score == 0.0
    assert pred.service == "frontend"


def test_hybrid_detector_save_and_load(tmp_path: Path, sample_normal_events, sample_error_events):
    """Verify joblib model serialization preserves detector predictions exactly."""
    detector = HybridLogAnomalyDetector(anomaly_threshold=0.55)
    detector.fit_windows([{"service": "checkoutservice", "events": sample_normal_events}])

    orig_pred = detector.score_events("checkoutservice", 1700000000.0, sample_error_events)

    save_file = tmp_path / "log_anomaly_model.joblib"
    detector.save(save_file)
    assert save_file.exists()

    loaded_detector = HybridLogAnomalyDetector()
    loaded_detector.load(save_file)
    assert loaded_detector.is_trained

    loaded_pred = loaded_detector.score_events("checkoutservice", 1700000000.0, sample_error_events)

    assert loaded_pred.is_anomaly == orig_pred.is_anomaly
    assert pytest.approx(loaded_pred.anomaly_score, abs=1e-5) == orig_pred.anomaly_score
    assert loaded_pred.novel_templates == orig_pred.novel_templates
