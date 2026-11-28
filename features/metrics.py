"""Metric feature engineering and derived calculation utilities for AEGIS.

Shared between offline dataset generation and online real-time inference.
"""

import numpy as np

from features.schemas import ServiceMetricPoint


def compute_memory_slope(
    timestamps: np.ndarray,
    memory_bytes: np.ndarray,
) -> tuple[float, float]:
    """Calculate the rate of memory growth (slope) using Ordinary Least Squares (OLS).

    Args:
        timestamps: 1D array of epoch timestamps in seconds.
        memory_bytes: 1D array of working set memory in bytes.

    Returns:
        Tuple of (slope_bytes_per_sec, slope_mib_per_min).
        Returns (0.0, 0.0) if fewer than 2 valid points or timestamp variance is zero.
    """
    if len(timestamps) < 2 or len(memory_bytes) < 2:
        return 0.0, 0.0

    # Ensure finite numeric values
    mask = np.isfinite(timestamps) & np.isfinite(memory_bytes)
    t = timestamps[mask]
    y = memory_bytes[mask]

    if len(t) < 2:
        return 0.0, 0.0

    t_var = np.var(t)
    if t_var <= 1e-9:
        return 0.0, 0.0

    # OLS linear regression slope: Cov(t, y) / Var(t)
    cov_ty = np.mean((t - np.mean(t)) * (y - np.mean(y)))
    slope_bytes_per_sec = float(cov_ty / t_var)

    # Convert bytes/sec to MiB/min: (bytes * 60) / (1024 * 1024)
    slope_mib_per_min = float(slope_bytes_per_sec * 60.0 / (1024.0 * 1024.0))

    return slope_bytes_per_sec, slope_mib_per_min


def compute_memory_percent(working_set_bytes: float, limit_bytes: float) -> float:
    """Calculate memory utilization percentage relative to container limit.

    Args:
        working_set_bytes: Current memory working set in bytes.
        limit_bytes: Container memory limit in bytes.

    Returns:
        Memory utilization as percentage (e.g. 75.5 for 75.5%).
        Returns 0.0 if limit is not set, <= 0, or non-finite.
    """
    if not np.isfinite(working_set_bytes) or not np.isfinite(limit_bytes):
        return 0.0
    if limit_bytes <= 0:
        return 0.0

    pct = (working_set_bytes / limit_bytes) * 100.0
    return float(max(0.0, pct))


def compute_p95_from_histogram(buckets: dict[float, float]) -> float:
    """Calculate 95th percentile latency from Prometheus cumulative histogram buckets.

    Uses linear interpolation across upper bounds (le) matching the
    Prometheus histogram_quantile algorithm.

    Args:
        buckets: Mapping of upper bound `le` (float) to cumulative count (float).

    Returns:
        Estimated p95 latency in the bucket unit (typically milliseconds).
        Returns 0.0 if no buckets or total count is 0.
    """
    if not buckets:
        return 0.0

    # Sort buckets by upper bound
    sorted_buckets = sorted(buckets.items(), key=lambda x: x[0])
    total_count = sorted_buckets[-1][1]

    if total_count <= 0 or not np.isfinite(total_count):
        return 0.0

    rank = 0.95 * total_count

    lower_bound = 0.0
    lower_count = 0.0

    for upper_bound, count in sorted_buckets:
        if count >= rank:
            # Linear interpolation within this bucket
            count_delta = count - lower_count
            if count_delta <= 0:
                return float(lower_bound)
            fraction = (rank - lower_count) / count_delta
            if np.isinf(upper_bound):
                return float(lower_bound)
            p95 = lower_bound + fraction * (upper_bound - lower_bound)
            return float(max(0.0, p95))
        lower_bound = upper_bound
        lower_count = count

    return (
        float(sorted_buckets[-1][0]) if not np.isinf(sorted_buckets[-1][0]) else float(lower_bound)
    )


def summarize_metric_points(points: list[ServiceMetricPoint]) -> dict[str, float]:
    """Summarize a time window of ServiceMetricPoints into aggregate features.

    Args:
        points: List of metric samples in chronological order.

    Returns:
        Dictionary of summarized metric features.
    """
    if not points:
        return {
            "memory_working_set_bytes": 0.0,
            "memory_limit_bytes": 0.0,
            "memory_percent": 0.0,
            "memory_slope_bytes_per_sec": 0.0,
            "memory_slope_mib_per_min": 0.0,
            "cpu_usage_cores": 0.0,
            "cpu_throttling_ratio": 0.0,
            "restart_count": 0,
            "request_rate": 0.0,
            "error_rate": 0.0,
            "p95_latency_ms": 0.0,
            "seconds_since_last_deploy": 0.0,
        }

    # Sort chronologically by timestamp
    sorted_points = sorted(points, key=lambda p: p.timestamp)
    latest = sorted_points[-1]

    # Compute memory slope across the entire window
    ts = np.array([p.timestamp for p in sorted_points], dtype=np.float64)
    mems = np.array([p.memory_working_set_bytes for p in sorted_points], dtype=np.float64)
    slope_bps, slope_mpm = compute_memory_slope(ts, mems)

    mem_pct = compute_memory_percent(
        latest.memory_working_set_bytes,
        latest.memory_limit_bytes,
    )

    return {
        "memory_working_set_bytes": float(latest.memory_working_set_bytes),
        "memory_limit_bytes": float(latest.memory_limit_bytes),
        "memory_percent": mem_pct,
        "memory_slope_bytes_per_sec": slope_bps,
        "memory_slope_mib_per_min": slope_mpm,
        "cpu_usage_cores": float(latest.cpu_usage_cores),
        "cpu_throttling_ratio": float(latest.cpu_throttling_ratio),
        "restart_count": int(latest.restart_count),
        "request_rate": float(latest.request_rate),
        "error_rate": float(latest.error_rate),
        "p95_latency_ms": float(latest.p95_latency_ms),
        "seconds_since_last_deploy": float(latest.seconds_since_last_deploy),
    }
