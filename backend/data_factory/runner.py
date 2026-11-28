"""Automated chaos experiment runner and dataset export for AEGIS.

Orchestrates clean cluster reset -> warm-up -> fault/benign injection ->
telemetry capture -> feature pipeline -> Parquet export -> split registry.
"""

import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from backend.data_factory.clients.kubernetes import KubernetesClient
from backend.data_factory.clients.loki import LokiClient
from backend.data_factory.clients.prometheus import PrometheusClient
from backend.data_factory.faults.base import BaseFaultInjector
from backend.data_factory.splits import SplitManager
from features.pipeline import FeaturePipeline

BOUTIQUE_SERVICES = [
    "frontend",
    "cartservice",
    "productcatalogservice",
    "currencyservice",
    "paymentservice",
    "shippingservice",
    "emailservice",
    "checkoutservice",
    "recommendationservice",
    "adservice",
    "loadgenerator",
]


class ExperimentRunner:
    """Orchestrates end-to-end chaos experiment runs and dataset exports."""

    def __init__(
        self,
        output_dir: Path | str = "data/runs",
        k8s_client: KubernetesClient | None = None,
        prom_client: PrometheusClient | None = None,
        loki_client: LokiClient | None = None,
        feature_pipeline: FeaturePipeline | None = None,
        split_manager: SplitManager | None = None,
        services: list[str] | None = None,
    ) -> None:
        """Initialize experiment runner."""
        self.output_dir = Path(output_dir)
        self.k8s_client = k8s_client or KubernetesClient(default_namespace="boutique")
        self.prom_client = prom_client or PrometheusClient()
        self.loki_client = loki_client or LokiClient()
        self.feature_pipeline = feature_pipeline or FeaturePipeline()
        self.split_manager = split_manager or SplitManager()
        self.services = services or BOUTIQUE_SERVICES
        self._proxy_proc: subprocess.Popen | None = None

    def start_proxy_if_needed(self) -> None:
        """Ensure kubectl proxy is running for Prometheus and Loki access."""
        try:
            self.prom_client.query_instant("up", timeout=3)
        except Exception:
            # Launch background kubectl proxy
            self._proxy_proc = subprocess.Popen(
                ["kubectl", "proxy", "--port=8001"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            time.sleep(2)

    def stop_proxy(self) -> None:
        """Stop background kubectl proxy if launched by this runner."""
        if self._proxy_proc:
            try:
                self._proxy_proc.terminate()
                self._proxy_proc.wait(timeout=5)
            except Exception:
                self._proxy_proc.kill()
            self._proxy_proc = None

    def run_experiment(
        self,
        run_id: str,
        run_type: str = "fault_observe",
        fault_injector: BaseFaultInjector | None = None,
        warmup_seconds: int = 120,
        observation_seconds: int = 300,
        stabilization_seconds: int = 15,
        assigned_split: str = "train",
    ) -> dict[str, Any]:
        """Execute a complete chaos experiment lifecycle.

        Args:
            run_id: Unique run ID (e.g. 'run_001_memleak_rec').
            run_type: One of 'normal_short', 'fault_observe', 'fault_action', 'benign'.
            fault_injector: Optional BaseFaultInjector instance.
            warmup_seconds: Pre-injection steady load duration in seconds.
            observation_seconds: Post-injection observation duration in seconds.
            assigned_split: Dataset split ('train', 'val', 'test').

        Returns:
            Dictionary containing run metadata and summary statistics.
        """
        self.start_proxy_if_needed()

        run_path = self.output_dir / run_id
        run_path.mkdir(parents=True, exist_ok=True)

        start_time = time.time()
        fault_meta: dict[str, Any] = {}

        # 1. Pre-flight health check
        self.k8s_client.wait_for_healthy_cluster(namespace="boutique", timeout=120)

        # 2. Warm-up phase
        time.sleep(warmup_seconds)

        # 3. Fault / Benign Injection
        inject_time = time.time()
        if fault_injector:
            fault_meta = fault_injector.inject()

        # 4. Observation phase
        time.sleep(observation_seconds)

        # 5. Recovery phase
        recover_time = time.time()
        if fault_injector:
            recover_meta = fault_injector.recover()
            fault_meta["recover"] = recover_meta

        # Allow cluster to stabilize post-recovery
        if stabilization_seconds > 0:
            time.sleep(stabilization_seconds)
        end_time = time.time()

        # 6. Telemetry extraction from Prometheus & Loki
        metrics_by_svc = self.prom_client.fetch_service_metrics_range(
            services=self.services,
            start=start_time,
            end=end_time,
            step="15s",
        )

        logs_by_svc = self.loki_client.fetch_service_logs_range(
            services=self.services,
            start=start_time,
            end=end_time,
            namespace="boutique",
        )

        # 7. Feature pipeline transformation
        feature_vectors = []
        all_metric_rows = []
        all_log_rows = []

        for svc in self.services:
            svc_metrics = metrics_by_svc.get(svc, [])
            svc_logs = logs_by_svc.get(svc, [])

            for m in svc_metrics:
                all_metric_rows.append(
                    {
                        "timestamp": m.timestamp,
                        "service": m.service,
                        "memory_working_set_bytes": m.memory_working_set_bytes,
                        "memory_limit_bytes": m.memory_limit_bytes,
                        "cpu_usage_cores": m.cpu_usage_cores,
                        "cpu_throttling_ratio": m.cpu_throttling_ratio,
                        "restart_count": m.restart_count,
                        "request_rate": m.request_rate,
                        "error_rate": m.error_rate,
                        "p95_latency_ms": m.p95_latency_ms,
                    }
                )

            for l_ev in svc_logs:
                all_log_rows.append(
                    {
                        "timestamp": l_ev.timestamp,
                        "service": l_ev.service,
                        "message": l_ev.message,
                        "severity": l_ev.severity,
                    }
                )

            # Build sliding windows for feature vectors
            if svc_metrics:
                vector = self.feature_pipeline.extract_service_features(
                    service=svc,
                    metric_points=svc_metrics,
                    log_events=svc_logs,
                    window_duration_seconds=300.0,
                )
                feature_vectors.append(vector)

        # 8. Export to Parquet
        df_metrics = pd.DataFrame(all_metric_rows)
        df_logs = pd.DataFrame(all_log_rows)
        df_features = self.feature_pipeline.extract_features_dataframe(feature_vectors)

        if not df_metrics.empty:
            df_metrics.to_parquet(run_path / "metrics.parquet", index=False)
        if not df_logs.empty:
            df_logs.to_parquet(run_path / "logs.parquet", index=False)
        if not df_features.empty:
            df_features.to_parquet(run_path / "features.parquet", index=False)

        # 9. Metadata serialization
        metadata = {
            "run_id": run_id,
            "run_type": run_type,
            "split": assigned_split,
            "created_at": datetime.now(UTC).isoformat(),
            "start_time": start_time,
            "inject_time": inject_time,
            "recover_time": recover_time,
            "end_time": end_time,
            "duration_seconds": round(end_time - start_time, 2),
            "services_tracked": self.services,
            "total_metric_samples": len(df_metrics),
            "total_log_events": len(df_logs),
            "total_feature_vectors": len(df_features),
            "fault_metadata": fault_meta,
        }

        with open(run_path / "metadata.json", "w", encoding="utf-8") as f:
            json.dump(metadata, f, indent=2)

        # 10. Register in split manifest
        self.split_manager.assign_run(
            run_id=run_id,
            split=assigned_split,
            run_metadata={
                "run_type": run_type,
                "fault_type": fault_meta.get("fault_type", "none"),
                "target_service": fault_meta.get("target_service", "none"),
                "duration_seconds": metadata["duration_seconds"],
            },
        )

        return metadata
