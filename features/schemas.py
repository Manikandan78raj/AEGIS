"""Feature schemas and data models for AEGIS.

Shared between offline dataset generation and online real-time inference
to strictly prevent train/serve feature skew.
"""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ServiceMetricPoint:
    """A single 15-second metric sample for a service."""

    timestamp: float
    service: str
    memory_working_set_bytes: float
    memory_limit_bytes: float
    cpu_usage_cores: float
    cpu_throttling_ratio: float = 0.0
    restart_count: int = 0
    request_rate: float = 0.0
    error_rate: float = 0.0
    p95_latency_ms: float = 0.0
    seconds_since_last_deploy: float = 0.0


@dataclass
class ServiceLogEvent:
    """A single log event captured for a service."""

    timestamp: float
    service: str
    message: str
    severity: str = "INFO"


@dataclass
class ServiceFeatureVector:
    """Engineered feature vector for a single service over a sliding window."""

    timestamp: float
    service: str
    window_duration_seconds: float

    # Resource features
    memory_working_set_bytes: float
    memory_limit_bytes: float
    memory_percent: float
    memory_slope_bytes_per_sec: float
    memory_slope_mib_per_min: float
    cpu_usage_cores: float
    cpu_throttling_ratio: float
    restart_count: int

    # OTel RED metrics
    request_rate: float
    error_rate: float
    p95_latency_ms: float

    # Deployment context
    seconds_since_last_deploy: float

    # Log features
    log_line_count: int = 0
    log_error_count: int = 0
    log_error_ratio: float = 0.0
    unique_template_count: int = 0
    new_template_count: int = 0
    template_ids: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert feature vector to dictionary for DataFrame serialization."""
        return {
            "timestamp": self.timestamp,
            "service": self.service,
            "window_duration_seconds": self.window_duration_seconds,
            "memory_working_set_bytes": self.memory_working_set_bytes,
            "memory_limit_bytes": self.memory_limit_bytes,
            "memory_percent": self.memory_percent,
            "memory_slope_bytes_per_sec": self.memory_slope_bytes_per_sec,
            "memory_slope_mib_per_min": self.memory_slope_mib_per_min,
            "cpu_usage_cores": self.cpu_usage_cores,
            "cpu_throttling_ratio": self.cpu_throttling_ratio,
            "restart_count": self.restart_count,
            "request_rate": self.request_rate,
            "error_rate": self.error_rate,
            "p95_latency_ms": self.p95_latency_ms,
            "seconds_since_last_deploy": self.seconds_since_last_deploy,
            "log_line_count": self.log_line_count,
            "log_error_count": self.log_error_count,
            "log_error_ratio": self.log_error_ratio,
            "unique_template_count": self.unique_template_count,
            "new_template_count": self.new_template_count,
        }
