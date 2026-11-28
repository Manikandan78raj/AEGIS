"""Unit tests for Failure Forecaster Baseline Ladder (Tier 0, Tier 1, Tier 2)."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from features.schemas import ServiceFeatureVector
from training.forecaster import (
    LinearExtrapolationForecaster,
    StaticThresholdForecaster,
    XGBoostForecaster,
    evaluate_forecaster_predictions,
)


def create_sample_vector(
    service: str = "cartservice",
    timestamp: float = 1000.0,
    memory_working_set_bytes: float = 50 * 1024 * 1024,
    memory_limit_bytes: float = 128 * 1024 * 1024,
    memory_percent: float = 39.06,
    memory_slope_bytes_per_sec: float = 0.0,
    memory_slope_mib_per_min: float = 0.0,
    cpu_usage_cores: float = 0.05,
    cpu_throttling_ratio: float = 0.0,
    restart_count: int = 0,
    request_rate: float = 20.0,
    error_rate: float = 0.0,
    p95_latency_ms: float = 5.0,
) -> ServiceFeatureVector:
    """Helper to construct a ServiceFeatureVector with default healthy values."""
    return ServiceFeatureVector(
        timestamp=timestamp,
        service=service,
        window_duration_seconds=300.0,
        memory_working_set_bytes=memory_working_set_bytes,
        memory_limit_bytes=memory_limit_bytes,
        memory_percent=memory_percent,
        memory_slope_bytes_per_sec=memory_slope_bytes_per_sec,
        memory_slope_mib_per_min=memory_slope_mib_per_min,
        cpu_usage_cores=cpu_usage_cores,
        cpu_throttling_ratio=cpu_throttling_ratio,
        restart_count=restart_count,
        request_rate=request_rate,
        error_rate=error_rate,
        p95_latency_ms=p95_latency_ms,
        seconds_since_last_deploy=120.0,
        log_line_count=10,
        log_error_count=0,
        log_error_ratio=0.0,
        unique_template_count=3,
        new_template_count=0,
    )


class TestStaticThresholdForecaster:
    """Tests for Tier 0 Static Threshold Alerting."""

    def test_healthy_service_no_alert(self):
        forecaster = StaticThresholdForecaster()
        vec = create_sample_vector(memory_percent=50.0, restart_count=0)
        pred = forecaster.predict_vector(vec)

        assert pred.is_alert is False
        assert pred.risk_score == 0.0
        assert pred.predicted_time_to_failure_seconds is None

    def test_memory_threshold_breach(self):
        forecaster = StaticThresholdForecaster(memory_percent_threshold=85.0)
        vec = create_sample_vector(memory_percent=88.5)
        pred = forecaster.predict_vector(vec)

        assert pred.is_alert is True
        assert pred.risk_score == 1.0
        assert "Memory usage" in pred.alert_reason

    def test_restart_count_alert(self):
        forecaster = StaticThresholdForecaster()
        vec = create_sample_vector(restart_count=1)
        pred = forecaster.predict_vector(vec)

        assert pred.is_alert is True
        assert "Restart count" in pred.alert_reason


class TestLinearExtrapolationForecaster:
    """Tests for Tier 1 Linear Trend Extrapolation (predict_linear)."""

    def test_flat_memory_no_alert(self):
        forecaster = LinearExtrapolationForecaster(horizon_seconds=600.0)
        vec = create_sample_vector(memory_slope_bytes_per_sec=0.0)
        pred = forecaster.predict_vector(vec)

        assert pred.is_alert is False
        assert pred.predicted_time_to_failure_seconds is None

    def test_predict_linear_oom_extrapolation(self):
        """Simulate a memory leak: 100 MiB current, 128 MiB limit (28 MiB remaining).

        Slope is 0.5 MiB/sec (30 MiB/min).
        Expected time to breach: 28 / 0.5 = 56 seconds.
        """
        forecaster = LinearExtrapolationForecaster(horizon_seconds=600.0)
        limit_bytes = 128.0 * 1024 * 1024
        working_set = 100.0 * 1024 * 1024
        slope_bytes_per_sec = 0.5 * 1024 * 1024
        slope_mib_per_min = 30.0

        vec = create_sample_vector(
            memory_working_set_bytes=working_set,
            memory_limit_bytes=limit_bytes,
            memory_percent=(working_set / limit_bytes) * 100.0,
            memory_slope_bytes_per_sec=slope_bytes_per_sec,
            memory_slope_mib_per_min=slope_mib_per_min,
        )

        pred = forecaster.predict_vector(vec)

        assert pred.is_alert is True
        assert pred.risk_score >= 0.50
        assert pred.predicted_time_to_failure_seconds is not None
        assert pred.predicted_time_to_failure_seconds == pytest.approx(56.0, abs=1.0)
        assert "projected to breach" in pred.alert_reason

    def test_slope_too_slow_no_alert(self):
        """Slope is positive but breach would occur far beyond the 10-minute horizon."""
        forecaster = LinearExtrapolationForecaster(horizon_seconds=600.0)
        limit_bytes = 128.0 * 1024 * 1024
        working_set = 64.0 * 1024 * 1024  # 64 MiB remaining
        slope_bytes_per_sec = 1024.0  # ~1 KiB/s -> would take 65,536s > 600s
        slope_mib_per_min = (slope_bytes_per_sec * 60) / (1024 * 1024)

        vec = create_sample_vector(
            memory_working_set_bytes=working_set,
            memory_limit_bytes=limit_bytes,
            memory_slope_bytes_per_sec=slope_bytes_per_sec,
            memory_slope_mib_per_min=slope_mib_per_min,
        )

        pred = forecaster.predict_vector(vec)
        assert pred.is_alert is False


class TestXGBoostForecaster:
    """Tests for Tier 2 Tabular XGBoost Forecaster."""

    @pytest.fixture
    def synthetic_dataset(self) -> tuple[pd.DataFrame, np.ndarray]:
        """Generate synthetic normal and failing feature vectors."""
        rows = []
        labels = []

        np.random.seed(42)
        # Normal samples
        for i in range(50):
            vec = create_sample_vector(
                timestamp=1000.0 + i * 15.0,
                memory_percent=float(np.random.uniform(20.0, 60.0)),
                memory_slope_mib_per_min=float(np.random.uniform(-0.1, 0.1)),
                cpu_throttling_ratio=float(np.random.uniform(0.0, 0.05)),
            )
            rows.append(vec.to_dict())
            labels.append(0)

        # Failure samples (steep memory leak or severe throttling)
        for i in range(25):
            vec = create_sample_vector(
                timestamp=2000.0 + i * 15.0,
                memory_percent=float(np.random.uniform(75.0, 95.0)),
                memory_slope_mib_per_min=float(np.random.uniform(5.0, 20.0)),
                memory_slope_bytes_per_sec=float(np.random.uniform(50000.0, 200000.0)),
                cpu_throttling_ratio=float(np.random.uniform(0.3, 0.8)),
            )
            rows.append(vec.to_dict())
            labels.append(1)

        df = pd.DataFrame(rows)
        y = np.array(labels, dtype=int)
        return df, y

    def test_xgboost_fit_and_prediction(self, synthetic_dataset):
        df, y = synthetic_dataset
        forecaster = XGBoostForecaster(n_estimators=20, max_depth=3)
        forecaster.fit(df, y)
        assert forecaster.is_trained is True

        # Test on healthy vector
        healthy_vec = create_sample_vector(memory_percent=30.0, memory_slope_mib_per_min=0.0)
        healthy_pred = forecaster.predict_vector(healthy_vec)
        assert healthy_pred.risk_score < 0.50
        assert healthy_pred.is_alert is False

        # Test on critical failure vector
        failing_vec = create_sample_vector(
            memory_percent=90.0,
            memory_slope_mib_per_min=15.0,
            memory_slope_bytes_per_sec=150000.0,
            cpu_throttling_ratio=0.60,
        )
        failing_pred = forecaster.predict_vector(failing_vec)
        assert failing_pred.risk_score >= 0.50
        assert failing_pred.is_alert is True

    def test_xgboost_model_save_and_load(self, synthetic_dataset, tmp_path: Path):
        df, y = synthetic_dataset
        forecaster = XGBoostForecaster(n_estimators=10)
        forecaster.fit(df, y)

        model_path = tmp_path / "xgb_model.json"
        forecaster.save(model_path)
        assert model_path.exists()

        loaded_forecaster = XGBoostForecaster(model_file=model_path)
        assert loaded_forecaster.is_trained is True

        vec = create_sample_vector(memory_percent=88.0, memory_slope_mib_per_min=12.0)
        pred1 = forecaster.predict_vector(vec)
        pred2 = loaded_forecaster.predict_vector(vec)
        assert pred1.risk_score == pytest.approx(pred2.risk_score, abs=1e-4)


class TestForecasterEvaluationHarness:
    """Tests for benchmark metrics and evaluation report generation."""

    def test_evaluation_metrics_calculation(self):
        from training.forecaster.base import ForecasterPrediction

        # Synthetic 5-sample evaluation
        predictions = [
            ForecasterPrediction(
                service="cart",
                timestamp=100.0,
                risk_score=0.9,
                is_alert=True,
                predicted_time_to_failure_seconds=150.0,
                alert_reason="Alert",
                model_name="test_model",
                model_tier="tier1_linear",
            ),
            ForecasterPrediction(
                service="cart",
                timestamp=115.0,
                risk_score=0.85,
                is_alert=True,
                predicted_time_to_failure_seconds=135.0,
                alert_reason="Alert",
                model_name="test_model",
                model_tier="tier1_linear",
            ),
            ForecasterPrediction(
                service="cart",
                timestamp=130.0,
                risk_score=0.1,
                is_alert=False,
                predicted_time_to_failure_seconds=None,
                alert_reason="Normal",
                model_name="test_model",
                model_tier="tier1_linear",
            ),
            ForecasterPrediction(
                service="cart",
                timestamp=145.0,
                risk_score=0.05,
                is_alert=False,
                predicted_time_to_failure_seconds=None,
                alert_reason="Normal",
                model_name="test_model",
                model_tier="tier1_linear",
            ),
        ]

        y_true = [1, 1, 0, 0]
        actual_failure_ts = [250.0, 250.0, None, None]

        report = evaluate_forecaster_predictions(
            predictions=predictions,
            ground_truth_labels=y_true,
            actual_failure_timestamps=actual_failure_ts,
            evaluation_duration_hours=0.5,
        )

        assert report.total_eval_windows == 4
        assert report.positive_windows == 2
        assert report.negative_windows == 2
        assert report.alert_count == 2
        assert report.precision == pytest.approx(1.0)
        assert report.recall == pytest.approx(1.0)
        assert report.f1 == pytest.approx(1.0)
        assert report.pr_auc == pytest.approx(1.0)
        assert report.false_alarms_per_hour == 0.0
        # Mean lead time: (250-100 = 150) + (250-115 = 135) / 2 = 142.5s
        assert report.mean_lead_time_seconds == pytest.approx(142.5)
