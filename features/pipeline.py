"""End-to-end feature pipeline for AEGIS.

Combines metrics and logs into unified ServiceFeatureVectors and DataFrames.
Used identically by offline dataset generation and online real-time inference.
"""

import pandas as pd

from features.logs import LogFeatureExtractor
from features.metrics import summarize_metric_points
from features.schemas import (
    ServiceFeatureVector,
    ServiceLogEvent,
    ServiceMetricPoint,
)


class FeaturePipeline:
    """Unified pipeline for transforming raw telemetry into ML feature vectors."""

    def __init__(self, log_extractor: LogFeatureExtractor | None = None) -> None:
        """Initialize feature pipeline with an optional shared log extractor."""
        self.log_extractor = log_extractor or LogFeatureExtractor()

    def reset(self) -> None:
        """Reset internal state (e.g. log templates) between independent runs."""
        self.log_extractor.reset()

    def extract_service_features(
        self,
        service: str,
        metric_points: list[ServiceMetricPoint],
        log_events: list[ServiceLogEvent] | None = None,
        window_duration_seconds: float = 300.0,
        current_timestamp: float | None = None,
    ) -> ServiceFeatureVector:
        """Transform windowed telemetry for a single service into a feature vector.

        Args:
            service: Microservice name (e.g. 'cartservice').
            metric_points: Time-ordered metric points over the window.
            log_events: Optional time-ordered log events over the window.
            window_duration_seconds: Duration of the evaluation window (default: 300s / 5m).
            current_timestamp: Explicit timestamp for the vector. If None, uses latest metric.

        Returns:
            ServiceFeatureVector ready for ML evaluation or storage.
        """
        logs = log_events or []

        # Metric features
        metric_feats = summarize_metric_points(metric_points)

        # Log features
        log_feats = self.log_extractor.extract_log_features(logs)

        # Determine reference timestamp
        if current_timestamp is not None:
            ts = float(current_timestamp)
        elif metric_points:
            ts = float(max(p.timestamp for p in metric_points))
        elif logs:
            ts = float(max(e.timestamp for e in logs))
        else:
            ts = 0.0

        return ServiceFeatureVector(
            timestamp=ts,
            service=service,
            window_duration_seconds=float(window_duration_seconds),
            memory_working_set_bytes=metric_feats["memory_working_set_bytes"],
            memory_limit_bytes=metric_feats["memory_limit_bytes"],
            memory_percent=metric_feats["memory_percent"],
            memory_slope_bytes_per_sec=metric_feats["memory_slope_bytes_per_sec"],
            memory_slope_mib_per_min=metric_feats["memory_slope_mib_per_min"],
            cpu_usage_cores=metric_feats["cpu_usage_cores"],
            cpu_throttling_ratio=metric_feats["cpu_throttling_ratio"],
            restart_count=int(metric_feats["restart_count"]),
            request_rate=metric_feats["request_rate"],
            error_rate=metric_feats["error_rate"],
            p95_latency_ms=metric_feats["p95_latency_ms"],
            seconds_since_last_deploy=metric_feats["seconds_since_last_deploy"],
            log_line_count=int(log_feats["log_line_count"]),
            log_error_count=int(log_feats["log_error_count"]),
            log_error_ratio=float(log_feats["log_error_ratio"]),
            unique_template_count=int(log_feats["unique_template_count"]),
            new_template_count=int(log_feats["new_template_count"]),
            template_ids=log_feats["template_ids"],
        )

    def extract_features_dataframe(
        self,
        vectors: list[ServiceFeatureVector],
    ) -> pd.DataFrame:
        """Convert a list of feature vectors into a clean Pandas DataFrame.

        Enforces column ordering and schema consistency for parquet serialization.

        Args:
            vectors: List of ServiceFeatureVector objects.

        Returns:
            Pandas DataFrame containing tabular feature records.
        """
        if not vectors:
            return pd.DataFrame(
                columns=[
                    "timestamp",
                    "service",
                    "window_duration_seconds",
                    "memory_working_set_bytes",
                    "memory_limit_bytes",
                    "memory_percent",
                    "memory_slope_bytes_per_sec",
                    "memory_slope_mib_per_min",
                    "cpu_usage_cores",
                    "cpu_throttling_ratio",
                    "restart_count",
                    "request_rate",
                    "error_rate",
                    "p95_latency_ms",
                    "seconds_since_last_deploy",
                    "log_line_count",
                    "log_error_count",
                    "log_error_ratio",
                    "unique_template_count",
                    "new_template_count",
                ]
            )

        rows = [v.to_dict() for v in vectors]
        df = pd.DataFrame(rows)

        # Drop template_ids from tabular dataframe (or store as json if needed)
        if "template_ids" in df.columns:
            df = df.drop(columns=["template_ids"])

        # Enforce column datatypes
        type_cast: dict[str, str] = {
            "timestamp": "float64",
            "service": "string",
            "window_duration_seconds": "float64",
            "memory_working_set_bytes": "float64",
            "memory_limit_bytes": "float64",
            "memory_percent": "float64",
            "memory_slope_bytes_per_sec": "float64",
            "memory_slope_mib_per_min": "float64",
            "cpu_usage_cores": "float64",
            "cpu_throttling_ratio": "float64",
            "restart_count": "int64",
            "request_rate": "float64",
            "error_rate": "float64",
            "p95_latency_ms": "float64",
            "seconds_since_last_deploy": "float64",
            "log_line_count": "int64",
            "log_error_count": "int64",
            "log_error_ratio": "float64",
            "unique_template_count": "int64",
            "new_template_count": "int64",
        }
        for col, dtype in type_cast.items():
            if col in df.columns:
                df[col] = df[col].astype(dtype)

        # Fill any unexpected NaN with 0.0 to prevent training failures
        df = df.fillna(0.0)

        return df
