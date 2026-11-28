"""Unit tests for AEGIS shared feature engineering library."""

import numpy as np
import pytest

from features import (
    FeaturePipeline,
    LogFeatureExtractor,
    ServiceFeatureVector,
    ServiceLogEvent,
    ServiceMetricPoint,
    compute_memory_percent,
    compute_memory_slope,
    compute_p95_from_histogram,
)


class TestMemoryCalculations:
    """Tests for memory slope and utilization calculations."""

    def test_slope_flat_line(self):
        """Flat memory consumption should have a slope of zero."""
        t = np.array([0.0, 15.0, 30.0, 45.0, 60.0])
        m = np.array([100.0, 100.0, 100.0, 100.0, 100.0])
        bps, mpm = compute_memory_slope(t, m)
        assert bps == pytest.approx(0.0, abs=1e-6)
        assert mpm == pytest.approx(0.0, abs=1e-6)

    def test_slope_known_linear_leak(self):
        """Simulate a steady 2.0 MiB/minute memory leak over a 5-minute window."""
        t = np.linspace(0, 300, 21)  # 21 samples spaced by 15s
        # 2.0 MiB/min = 2 * 1048576 bytes / 60 sec = 34952.533 bytes/sec
        bytes_per_sec = (2.0 * 1024 * 1024) / 60.0
        m = 50 * 1024 * 1024 + bytes_per_sec * t

        bps, mpm = compute_memory_slope(t, m)
        assert bps == pytest.approx(bytes_per_sec, rel=1e-4)
        assert mpm == pytest.approx(2.0, rel=1e-4)

    def test_slope_edge_cases(self):
        """Edge cases should return (0.0, 0.0) without throwing errors."""
        # Empty arrays
        assert compute_memory_slope(np.array([]), np.array([])) == (0.0, 0.0)

        # Single point
        assert compute_memory_slope(np.array([10.0]), np.array([100.0])) == (0.0, 0.0)

        # Zero variance in timestamps
        assert compute_memory_slope(np.array([10.0, 10.0]), np.array([100.0, 200.0])) == (0.0, 0.0)

        # NaNs and Infs present
        t = np.array([0.0, 15.0, np.nan, 45.0])
        m = np.array([100.0, 200.0, 300.0, np.inf])
        bps, mpm = compute_memory_slope(t, m)
        assert np.isfinite(bps)
        assert np.isfinite(mpm)

    def test_memory_percent_valid(self):
        """Valid memory percent calculation."""
        working_set = 64.0 * 1024 * 1024
        limit = 128.0 * 1024 * 1024
        assert compute_memory_percent(working_set, limit) == pytest.approx(50.0)

    def test_memory_percent_edge_cases(self):
        """Zero, negative, or invalid limit should safely return 0.0."""
        assert compute_memory_percent(100.0, 0.0) == 0.0
        assert compute_memory_percent(100.0, -50.0) == 0.0
        assert compute_memory_percent(100.0, np.nan) == 0.0


class TestLatencyCalculations:
    """Tests for p95 histogram percentile estimation."""

    def test_p95_empty(self):
        """Empty or zero-count buckets should return 0.0."""
        assert compute_p95_from_histogram({}) == 0.0
        assert compute_p95_from_histogram({10.0: 0.0, 50.0: 0.0}) == 0.0

    def test_p95_linear_interpolation(self):
        """Verify linear interpolation across cumulative buckets."""
        # 100 requests total: 50 under 10ms, 95 under 20ms, 100 under 50ms
        buckets = {
            10.0: 50.0,
            20.0: 95.0,
            50.0: 100.0,
            float("inf"): 100.0,
        }
        # rank = 0.95 * 100 = 95. Exact match on upper bound 20.0
        p95 = compute_p95_from_histogram(buckets)
        assert p95 == pytest.approx(20.0, abs=1e-2)


class TestLogFeatureExtraction:
    """Tests for Drain3 log template mining and error ratio detection."""

    def test_template_masking_and_clustering(self):
        extractor = LogFeatureExtractor()
        events = [
            ServiceLogEvent(100.0, "cartservice", "User 10.0.0.1 ordered item 4829"),
            ServiceLogEvent(105.0, "cartservice", "User 192.168.1.50 ordered item 129"),
            ServiceLogEvent(
                110.0,
                "cartservice",
                "ERROR: Connection failed to db at 0xdeadbeef",
            ),
        ]

        feats = extractor.extract_log_features(events)
        assert feats["log_line_count"] == 3
        assert feats["log_error_count"] == 1
        assert feats["log_error_ratio"] == pytest.approx(1.0 / 3.0)
        # First two lines should map to the same template after masking IP and numbers
        assert feats["unique_template_count"] == 2
        assert feats["new_template_count"] == 2

    def test_new_template_tracking(self):
        extractor = LogFeatureExtractor()

        # Window 1
        w1 = [ServiceLogEvent(10.0, "frontend", "HTTP GET /product/123 status 200")]
        res1 = extractor.extract_log_features(w1)
        assert res1["new_template_count"] == 1

        # Window 2 - same pattern, should NOT be marked as new
        w2 = [ServiceLogEvent(25.0, "frontend", "HTTP GET /product/999 status 200")]
        res2 = extractor.extract_log_features(w2)
        assert res2["new_template_count"] == 0

        # Window 3 - novel crash pattern, should be marked as new
        w3 = [ServiceLogEvent(40.0, "frontend", "CRITICAL: Out of memory in rendering pipeline")]
        res3 = extractor.extract_log_features(w3)
        assert res3["new_template_count"] == 1
        assert res3["log_error_count"] == 1


class TestFeaturePipeline:
    """Tests for the unified FeaturePipeline class."""

    def test_pipeline_end_to_end(self):
        pipeline = FeaturePipeline()

        points = [
            ServiceMetricPoint(
                timestamp=1000.0 + i * 15.0,
                service="recommendationservice",
                memory_working_set_bytes=50_000_000.0 + i * 100_000.0,
                memory_limit_bytes=100_000_000.0,
                cpu_usage_cores=0.15,
                request_rate=25.0,
                error_rate=0.01,
                p95_latency_ms=12.5,
            )
            for i in range(10)
        ]

        logs = [
            ServiceLogEvent(
                timestamp=1050.0,
                service="recommendationservice",
                message="RecommendationCache hit for user 441",
            ),
            ServiceLogEvent(
                timestamp=1100.0,
                service="recommendationservice",
                message="Error processing request: timeout",
                severity="ERROR",
            ),
        ]

        vector = pipeline.extract_service_features(
            service="recommendationservice",
            metric_points=points,
            log_events=logs,
            window_duration_seconds=300.0,
        )

        assert isinstance(vector, ServiceFeatureVector)
        assert vector.service == "recommendationservice"
        assert vector.memory_working_set_bytes == pytest.approx(50_000_000.0 + 9 * 100_000.0)
        assert vector.memory_limit_bytes == 100_000_000.0
        assert vector.memory_percent == pytest.approx(50.9)
        assert vector.memory_slope_bytes_per_sec > 0
        assert vector.log_line_count == 2
        assert vector.log_error_count == 1
        assert vector.log_error_ratio == pytest.approx(0.5)

        # Convert to DataFrame
        df = pipeline.extract_features_dataframe([vector])
        assert len(df) == 1
        assert not df.isna().any().any()
        assert df["service"].iloc[0] == "recommendationservice"
        assert df["memory_percent"].iloc[0] == pytest.approx(50.9)
