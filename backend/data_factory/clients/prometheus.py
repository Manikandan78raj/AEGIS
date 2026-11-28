"""Prometheus query client for AEGIS Data Factory."""

import math
from typing import Any

import requests

from features.schemas import ServiceMetricPoint

DEFAULT_PROMETHEUS_PROXY_URL = "http://127.0.0.1:8001/api/v1/namespaces/monitoring/services/http:aegis-monitoring-prometheus:9090/proxy/api/v1"


class PrometheusClient:
    """Client for querying Prometheus metrics over HTTP or Kubernetes API proxy."""

    def __init__(self, base_url: str = DEFAULT_PROMETHEUS_PROXY_URL) -> None:
        """Initialize client with the Prometheus API base endpoint."""
        self.base_url = base_url.rstrip("/")

    def query_instant(
        self,
        promql: str,
        timestamp: float | None = None,
        timeout: int = 15,
    ) -> list[dict[str, Any]]:
        """Execute an instant PromQL query."""
        params: dict[str, Any] = {"query": promql}
        if timestamp is not None:
            params["time"] = timestamp

        url = f"{self.base_url}/query"
        resp = requests.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data.get("data", {}).get("result", [])

    def query_range(
        self,
        promql: str,
        start: float,
        end: float,
        step: str = "15s",
        timeout: int = 30,
    ) -> list[dict[str, Any]]:
        """Execute a range PromQL query."""
        params = {
            "query": promql,
            "start": start,
            "end": end,
            "step": step,
        }
        url = f"{self.base_url}/query_range"
        resp = requests.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data.get("data", {}).get("result", [])

    def fetch_service_metrics_range(
        self,
        services: list[str],
        start: float,
        end: float,
        step: str = "15s",
    ) -> dict[str, list[ServiceMetricPoint]]:
        """Fetch all resource and RED metrics for services aligned into 15-second samples."""
        results_by_service: dict[str, list[ServiceMetricPoint]] = {s: [] for s in services}

        # PromQL queries for resource and OTel RED metrics
        queries = {
            "mem_working": 'container_memory_working_set_bytes{namespace="boutique", container="server"}',
            "mem_limit": 'container_spec_memory_limit_bytes{namespace="boutique", container="server"}',
            "cpu_usage": 'rate(container_cpu_usage_seconds_total{namespace="boutique", container="server"}[1m])',
            "cpu_throttled": (
                'rate(container_cpu_cfs_throttled_periods_total{namespace="boutique", container="server"}[1m]) / '
                'rate(container_cpu_cfs_periods_total{namespace="boutique", container="server"}[1m])'
            ),
            "restarts": 'sum by (pod) (kube_pod_container_status_restarts_total{namespace="boutique", container="server"})',
            "req_rate": "sum by (service_name) (rate(traces_spanmetrics_calls_total[1m]))",
            "err_rate": (
                'sum by (service_name) (rate(traces_spanmetrics_calls_total{status_code="STATUS_CODE_ERROR"}[1m])) / '
                "sum by (service_name) (rate(traces_spanmetrics_calls_total[1m]))"
            ),
            "p95_lat": (
                "histogram_quantile(0.95, sum by (le, service_name) "
                "(rate(traces_spanmetrics_latency_bucket[1m])))"
            ),
        }

        raw_metrics: dict[str, dict[str, dict[float, float]]] = {
            metric_name: {s: {} for s in services} for metric_name in queries
        }

        for metric_name, query_str in queries.items():
            try:
                data = self.query_range(query_str, start=start, end=end, step=step)
                for series in data:
                    metric_labels = series.get("metric", {})
                    # Identify service from service_name label or pod name prefix
                    svc = metric_labels.get("service_name")
                    if not svc:
                        pod = metric_labels.get("pod", "")
                        for candidate in services:
                            if pod.startswith(candidate):
                                svc = candidate
                                break

                    if svc and svc in raw_metrics[metric_name]:
                        for ts_val, str_val in series.get("values", []):
                            ts_float = round(float(ts_val), 1)
                            try:
                                val_float = float(str_val)
                                if not math.isnan(val_float):
                                    raw_metrics[metric_name][svc][ts_float] = val_float
                            except (ValueError, TypeError):
                                pass
            except Exception:
                # Queries with no data (e.g. 0 errors or no throttling) return empty
                pass

        # Align all timestamps into structured ServiceMetricPoint objects
        for svc in services:
            # Collect unique timestamps across metrics for this service
            timestamps = set()
            for metric_dict in raw_metrics.values():
                timestamps.update(metric_dict[svc].keys())

            sorted_ts = sorted(timestamps)
            for ts in sorted_ts:
                point = ServiceMetricPoint(
                    timestamp=ts,
                    service=svc,
                    memory_working_set_bytes=raw_metrics["mem_working"][svc].get(ts, 0.0),
                    memory_limit_bytes=raw_metrics["mem_limit"][svc].get(ts, 0.0),
                    cpu_usage_cores=raw_metrics["cpu_usage"][svc].get(ts, 0.0),
                    cpu_throttling_ratio=raw_metrics["cpu_throttled"][svc].get(ts, 0.0),
                    restart_count=int(raw_metrics["restarts"][svc].get(ts, 0)),
                    request_rate=raw_metrics["req_rate"][svc].get(ts, 0.0),
                    error_rate=raw_metrics["err_rate"][svc].get(ts, 0.0),
                    p95_latency_ms=raw_metrics["p95_lat"][svc].get(ts, 0.0),
                    seconds_since_last_deploy=0.0,
                )
                results_by_service[svc].append(point)

        return results_by_service
