"""CPU stress and throttling fault injector for AEGIS."""

import time
from typing import Any

from backend.data_factory.faults.base import BaseFaultInjector


class CpuStressFaultInjector(BaseFaultInjector):
    """Simulates CPU saturation and throttling by restricting container CPU limits."""

    def __init__(
        self,
        target_service: str = "productcatalogservice",
        throttled_cpu_limit: str = "25m",
        original_cpu_limit: str = "200m",
        namespace: str = "boutique",
        k8s_client: Any = None,
    ) -> None:
        """Initialize CPU stress fault injector."""
        super().__init__(
            target_service=target_service,
            namespace=namespace,
            k8s_client=k8s_client,
        )
        self.throttled_cpu_limit = throttled_cpu_limit
        self.original_cpu_limit = original_cpu_limit

    def inject(self) -> dict[str, Any]:
        """Throttle CPU limits on the deployment."""
        self.inject_timestamp = time.time()
        self.is_active = True

        patch = {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": "server",
                                "resources": {
                                    "limits": {"cpu": self.throttled_cpu_limit},
                                    "requests": {"cpu": "10m"},
                                },
                            }
                        ]
                    }
                }
            }
        }
        self.k8s_client.patch_deployment(self.target_service, patch, namespace=self.namespace)
        self.k8s_client.wait_for_rollout(self.target_service, namespace=self.namespace, timeout=60)

        return {
            "fault_type": "cpu_saturation",
            "target_service": self.target_service,
            "throttled_cpu_limit": self.throttled_cpu_limit,
            "inject_timestamp": self.inject_timestamp,
        }

    def recover(self) -> dict[str, Any]:
        """Restore original CPU limits."""
        patch = {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": "server",
                                "resources": {
                                    "limits": {"cpu": self.original_cpu_limit},
                                    "requests": {"cpu": "100m"},
                                },
                            }
                        ]
                    }
                }
            }
        }
        self.k8s_client.patch_deployment(self.target_service, patch, namespace=self.namespace)
        self.k8s_client.wait_for_rollout(self.target_service, namespace=self.namespace, timeout=60)

        self.recover_timestamp = time.time()
        self.is_active = False

        return {
            "fault_type": "cpu_saturation",
            "target_service": self.target_service,
            "recover_timestamp": self.recover_timestamp,
            "status": "recovered",
        }
