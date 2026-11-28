"""Grafana Loki log query client for AEGIS Data Factory."""

import json
from typing import Any

import requests

from features.schemas import ServiceLogEvent

DEFAULT_LOKI_PROXY_URL = "http://127.0.0.1:8001/api/v1/namespaces/monitoring/services/http:aegis-loki:3100/proxy/loki/api/v1"


class LokiClient:
    """Client for querying application logs from Grafana Loki over HTTP proxy."""

    def __init__(self, base_url: str = DEFAULT_LOKI_PROXY_URL) -> None:
        """Initialize client with the Loki API base endpoint."""
        self.base_url = base_url.rstrip("/")

    def query_range(
        self,
        logql: str,
        start_ns: int,
        end_ns: int,
        limit: int = 5000,
        timeout: int = 30,
    ) -> list[dict[str, Any]]:
        """Query log streams within a nanosecond epoch time range."""
        params = {
            "query": logql,
            "start": str(start_ns),
            "end": str(end_ns),
            "limit": limit,
        }
        url = f"{self.base_url}/query_range"
        resp = requests.get(url, params=params, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
        return data.get("data", {}).get("result", [])

    def fetch_service_logs_range(
        self,
        services: list[str],
        start: float,
        end: float,
        namespace: str = "boutique",
    ) -> dict[str, list[ServiceLogEvent]]:
        """Fetch and parse all application log events for services in a time window."""
        results: dict[str, list[ServiceLogEvent]] = {s: [] for s in services}

        # Convert float seconds to nanoseconds
        start_ns = int(start * 1e9)
        end_ns = int(end * 1e9)

        logql = f'{{namespace="{namespace}"}}'
        try:
            streams = self.query_range(logql, start_ns=start_ns, end_ns=end_ns, limit=5000)
        except Exception:
            return results

        for stream in streams:
            stream_labels = stream.get("stream", {})
            svc = stream_labels.get("app")
            if not svc:
                pod = stream_labels.get("pod", "")
                for candidate in services:
                    if pod.startswith(candidate):
                        svc = candidate
                        break

            if not svc or svc not in results:
                continue

            for ts_ns_str, line in stream.get("values", []):
                try:
                    ts_sec = float(ts_ns_str) / 1e9
                except (ValueError, TypeError):
                    ts_sec = start

                # Attempt to parse structured JSON log lines
                message = line
                severity = "INFO"
                try:
                    payload = json.loads(line)
                    if isinstance(payload, dict):
                        message = payload.get("message", line)
                        severity = payload.get("severity", payload.get("level", "INFO")).upper()
                except Exception:
                    # Plain text line
                    pass

                ev = ServiceLogEvent(
                    timestamp=ts_sec,
                    service=svc,
                    message=message,
                    severity=severity,
                )
                results[svc].append(ev)

        # Sort each service's log events chronologically
        for svc in services:
            results[svc].sort(key=lambda e: e.timestamp)

        return results
