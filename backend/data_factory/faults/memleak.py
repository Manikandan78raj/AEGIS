"""Memory leak fault injector for AEGIS.

Gradually increases memory working set at a defined rate until OOMKilled or timeout.
"""

import subprocess
import time
from typing import Any

from backend.data_factory.faults.base import BaseFaultInjector


class MemoryLeakFaultInjector(BaseFaultInjector):
    """Simulates a progressive linear memory leak in a target service container."""

    def __init__(
        self,
        target_service: str = "recommendationservice",
        rate_mib_per_sec: float = 1.0,
        target_total_mib: int = 150,
        namespace: str = "boutique",
        k8s_client: Any = None,
    ) -> None:
        """Initialize memory leak fault injector."""
        super().__init__(
            target_service=target_service,
            namespace=namespace,
            k8s_client=k8s_client,
        )
        self.rate_mib_per_sec = rate_mib_per_sec
        self.target_total_mib = target_total_mib
        self._bg_process: subprocess.Popen | None = None

    def inject(self) -> dict[str, Any]:
        """Start memory leak process inside the target pod."""
        pods = self.k8s_client.get_pod_names_for_service(self.target_service)
        if not pods:
            raise RuntimeError(f"No running pods found for service {self.target_service}")

        pod_name = pods[0]
        self.inject_timestamp = time.time()
        self.is_active = True

        # Python leak script: allocates 1 MiB every (1.0 / rate) seconds
        step_interval = 1.0 / max(0.1, self.rate_mib_per_sec)
        py_cmd = (
            f"import time; l=[]; "
            f"[(l.append(b'x'*1048576), time.sleep({step_interval})) "
            f"for _ in range({self.target_total_mib})]"
        )

        cmd = [
            "kubectl",
            "exec",
            "-n",
            self.namespace,
            pod_name,
            "-c",
            "server",
            "--",
            "python3",
            "-c",
            py_cmd,
        ]

        # Launch asynchronously in background
        self._bg_process = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        return {
            "fault_type": "memory_leak",
            "target_service": self.target_service,
            "pod_name": pod_name,
            "rate_mib_per_sec": self.rate_mib_per_sec,
            "target_total_mib": self.target_total_mib,
            "inject_timestamp": self.inject_timestamp,
        }

    def recover(self) -> dict[str, Any]:
        """Terminate memory leak process and verify container health."""
        if self._bg_process:
            try:
                self._bg_process.terminate()
                self._bg_process.wait(timeout=5)
            except Exception:
                self._bg_process.kill()
            self._bg_process = None

        self.recover_timestamp = time.time()
        self.is_active = False

        # If pod OOMKilled or needs reset, rollout restart
        try:
            self.k8s_client.rollout_restart(self.target_service, namespace=self.namespace)
            self.k8s_client.wait_for_rollout(
                self.target_service, namespace=self.namespace, timeout=60
            )
        except Exception:
            pass

        return {
            "fault_type": "memory_leak",
            "target_service": self.target_service,
            "recover_timestamp": self.recover_timestamp,
            "status": "recovered",
        }
