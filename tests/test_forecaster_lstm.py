"""Unit tests for Tier 3 Sequence Forecaster (LSTM) in AEGIS.

Tests sequence dataset building, PyTorch multi-task module forward pass,
model training, single-vector streaming inference with FIFO buffers,
model persistence (save/load), and buffer reset behavior.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

from features.schemas import ServiceFeatureVector
from training.forecaster.dataset import ForecasterDatasetBuilder
from training.forecaster.tier2_xgboost import FEATURE_COLUMNS
from training.forecaster.tier3_lstm import LSTMForecaster, LSTMPredictorModule


@pytest.fixture
def sample_feature_vector() -> ServiceFeatureVector:
    """Generate a nominal healthy ServiceFeatureVector."""
    return ServiceFeatureVector(
        timestamp=1700000000.0,
        service="frontend",
        window_duration_seconds=300.0,
        memory_working_set_bytes=100.0 * 1024 * 1024,
        memory_limit_bytes=250.0 * 1024 * 1024,
        memory_percent=40.0,
        memory_slope_bytes_per_sec=0.0,
        memory_slope_mib_per_min=0.0,
        cpu_usage_cores=0.15,
        cpu_throttling_ratio=0.0,
        restart_count=0,
        request_rate=25.0,
        error_rate=0.001,
        p95_latency_ms=12.5,
        seconds_since_last_deploy=3600.0,
        log_line_count=120,
        log_error_count=0,
        log_error_ratio=0.0,
        unique_template_count=8,
        new_template_count=0,
    )


@pytest.fixture
def synthetic_run_dataframe() -> pd.DataFrame:
    """Generate a multi-step DataFrame simulating 2 services across 20 windows each."""
    rows = []
    base_ts = 1700000000.0
    for svc in ["frontend", "checkoutservice"]:
        for i in range(20):
            ts = base_ts + i * 15.0
            is_fault = (svc == "checkoutservice") and (i >= 10)
            rows.append(
                {
                    "run_id": "run-synth-001",
                    "service": svc,
                    "timestamp": ts,
                    "memory_working_set_bytes": (220.0 if is_fault else 100.0) * 1024 * 1024,
                    "memory_limit_bytes": 250.0 * 1024 * 1024,
                    "memory_percent": 88.0 if is_fault else 40.0,
                    "memory_slope_bytes_per_sec": 500000.0 if is_fault else 0.0,
                    "memory_slope_mib_per_min": 28.6 if is_fault else 0.0,
                    "cpu_usage_cores": 0.85 if is_fault else 0.15,
                    "cpu_throttling_ratio": 0.65 if is_fault else 0.0,
                    "restart_count": 1 if is_fault else 0,
                    "request_rate": 20.0,
                    "error_rate": 0.12 if is_fault else 0.001,
                    "p95_latency_ms": 350.0 if is_fault else 15.0,
                    "seconds_since_last_deploy": 600.0,
                    "log_line_count": 250 if is_fault else 100,
                    "log_error_count": 45 if is_fault else 0,
                    "log_error_ratio": 0.18 if is_fault else 0.0,
                    "unique_template_count": 12 if is_fault else 6,
                    "new_template_count": 3 if is_fault else 0,
                    "label_failure_within_horizon": 1 if is_fault else 0,
                    "time_to_failure_seconds": max(0.0, 150.0 - (i - 10) * 15.0)
                    if is_fault
                    else 600.0,
                }
            )
    return pd.DataFrame(rows)


def test_lstm_module_forward_shapes():
    """Verify PyTorch multi-task LSTM forward shapes and output bounds."""
    module = LSTMPredictorModule(input_dim=17, hidden_dim=32, num_layers=1, dropout=0.0)
    batch_size = 4
    seq_len = 12
    x = torch.randn(batch_size, seq_len, 17)

    risk, ttf = module(x)

    assert risk.shape == (batch_size, 1)
    assert ttf.shape == (batch_size, 1)
    # Risk in [0, 1]
    assert (risk >= 0.0).all() and (risk <= 1.0).all()
    # TTF >= 0
    assert (ttf >= 0.0).all()


def test_dataset_sequence_creation(synthetic_run_dataframe):
    """Verify sliding sequence generation, left-padding, and metadata extraction."""
    builder = ForecasterDatasetBuilder()
    X, y_cls, y_reg, metadata = builder.create_sequences(
        synthetic_run_dataframe, FEATURE_COLUMNS, seq_len=12
    )

    assert X.shape == (40, 12, 17)
    assert y_cls.shape == (40,)
    assert y_reg.shape == (40,)
    assert len(metadata) == 40

    # Verify first sample was properly left-padded:
    # Time window 0 (the first observation) should be repeated across steps 0..11
    assert np.allclose(X[0, 0], X[0, 11])
    assert metadata[0]["service"] == "checkoutservice"
    assert metadata[0]["run_id"] == "run-synth-001"


def test_dataset_sequence_empty_dataframe():
    """Verify sequence generator gracefully handles empty input DataFrames."""
    builder = ForecasterDatasetBuilder()
    empty_df = pd.DataFrame()
    X, y_cls, y_reg, metadata = builder.create_sequences(empty_df, FEATURE_COLUMNS, seq_len=12)

    assert X.shape == (0, 12, len(FEATURE_COLUMNS))
    assert y_cls.shape == (0,)
    assert y_reg.shape == (0,)
    assert metadata == []


def test_lstm_forecaster_fit_and_predict(synthetic_run_dataframe):
    """Verify training loop reduces loss and predicts valid ForecasterPredictions."""
    builder = ForecasterDatasetBuilder()
    X, y_cls, y_reg, metadata = builder.create_sequences(
        synthetic_run_dataframe, FEATURE_COLUMNS, seq_len=6
    )

    forecaster = LSTMForecaster(
        seq_len=6,
        hidden_dim=16,
        num_layers=1,
        alert_threshold=0.50,
    )
    assert forecaster.model_tier == "tier3_lstm"
    assert not forecaster.is_trained

    history = forecaster.fit(X, y_cls, y_reg=y_reg, epochs=5, batch_size=16)

    assert forecaster.is_trained
    assert len(history["loss"]) == 5
    assert history["loss"][-1] <= history["loss"][0]

    preds = forecaster.predict_sequences(X, metadata)
    assert len(preds) == 40
    for p in preds:
        assert 0.0 <= p.risk_score <= 1.0
        assert p.model_tier == "tier3_lstm"
        if p.is_alert:
            assert p.predicted_time_to_failure_seconds is not None
            assert p.predicted_time_to_failure_seconds >= 0.0


def test_lstm_forecaster_streaming_single_vector(sample_feature_vector):
    """Verify online single-vector streaming inference with FIFO buffer accumulation."""
    forecaster = LSTMForecaster(seq_len=4, hidden_dim=16, num_layers=1)

    # First vector: buffer will pad from 1 to 4
    pred1 = forecaster.predict_vector(sample_feature_vector)
    assert pred1.service == "frontend"
    assert 0.0 <= pred1.risk_score <= 1.0

    # Stream 5 more vectors to verify deque maxlen behavior
    for i in range(5):
        vec = ServiceFeatureVector(
            timestamp=sample_feature_vector.timestamp + (i + 1) * 15.0,
            service="frontend",
            window_duration_seconds=300.0,
            memory_working_set_bytes=sample_feature_vector.memory_working_set_bytes,
            memory_limit_bytes=sample_feature_vector.memory_limit_bytes,
            memory_percent=sample_feature_vector.memory_percent,
            memory_slope_bytes_per_sec=0.0,
            memory_slope_mib_per_min=0.0,
            cpu_usage_cores=0.15,
            cpu_throttling_ratio=0.0,
            restart_count=0,
            request_rate=25.0,
            error_rate=0.001,
            p95_latency_ms=12.5,
            seconds_since_last_deploy=3600.0,
        )
        pred = forecaster.predict_vector(vec)
        assert pred.service == "frontend"

    assert len(forecaster._buffers["frontend"]) == 4


def test_lstm_forecaster_save_and_load(tmp_path: Path, synthetic_run_dataframe):
    """Verify trained LSTMForecaster weights and scaler round-trip via disk."""
    builder = ForecasterDatasetBuilder()
    X, y_cls, y_reg, metadata = builder.create_sequences(
        synthetic_run_dataframe, FEATURE_COLUMNS, seq_len=4
    )

    forecaster = LSTMForecaster(seq_len=4, hidden_dim=16, num_layers=1)
    forecaster.fit(X, y_cls, y_reg=y_reg, epochs=3, batch_size=16)

    orig_preds = forecaster.predict_sequences(X, metadata)

    save_path = tmp_path / "lstm_test_model.pt"
    forecaster.save(save_path)
    assert save_path.exists()

    loaded_forecaster = LSTMForecaster(model_file=save_path)
    assert loaded_forecaster.is_trained
    assert loaded_forecaster.seq_len == 4
    assert loaded_forecaster.hidden_dim == 16

    loaded_preds = loaded_forecaster.predict_sequences(X, metadata)
    assert len(loaded_preds) == len(orig_preds)

    for op, lp in zip(orig_preds, loaded_preds, strict=True):
        assert pytest.approx(op.risk_score, abs=1e-5) == lp.risk_score
        assert op.is_alert == lp.is_alert


def test_lstm_forecaster_predict_dataframe(synthetic_run_dataframe):
    """Verify DataFrame batch inference resets buffers and outputs expected predictions."""
    forecaster = LSTMForecaster(seq_len=4, hidden_dim=16, num_layers=1)
    preds = forecaster.predict_dataframe(synthetic_run_dataframe)

    assert len(preds) == len(synthetic_run_dataframe)
    for p in preds:
        assert p.model_tier == "tier3_lstm"
        assert 0.0 <= p.risk_score <= 1.0


def test_lstm_forecaster_reset_buffers(sample_feature_vector):
    """Verify reset_buffers empties all per-service historical state."""
    forecaster = LSTMForecaster(seq_len=4, hidden_dim=16, num_layers=1)
    forecaster.predict_vector(sample_feature_vector)
    assert "frontend" in forecaster._buffers

    forecaster.reset_buffers()
    assert len(forecaster._buffers) == 0
