"""CrashLoopBackOff and pod failure fault injector for AEGIS."""

import time
from typing import Any

from backend.data_factory.faults.base import BaseFaultInjector


class CrashLoopFaultInjector(BaseFaultInjector):
    """Simulates persistent CrashLoopBackOff and failure by injecting a failing command."""

    def __init__(
        self,
        target_service: str = "cartservice",
        namespace: str = "boutique",
        k8s_client: Any = None,
    ) -> None:
        """Initialize CrashLoop fault injector."""
        super().__init__(
            target_service=target_service,
            namespace=namespace,
            k8s_client=k8s_client,
        )

    def inject(self) -> dict[str, Any]:
        """Patch deployment with an invalid entrypoint command causing immediate crash."""
        self.inject_timestamp = time.time()
        self.is_active = True

        patch = {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": "server",
                                "command": ["/nonexistent-binary-crash-trigger"],
                            }
                        ]
                    }
                }
            }
        }
        self.k8s_client.patch_deployment(self.target_service, patch, namespace=self.namespace)

        return {
            "fault_type": "crash_loop",
            "target_service": self.target_service,
            "inject_timestamp": self.inject_timestamp,
        }

    def recover(self) -> dict[str, Any]:
        """Roll back the deployment to the previous healthy revision."""
        self.k8s_client.rollout_undo(self.target_service, namespace=self.namespace)
        self.k8s_client.wait_for_rollout(self.target_service, namespace=self.namespace, timeout=60)

        self.recover_timestamp = time.time()
        self.is_active = False

        return {
            "fault_type": "crash_loop",
            "target_service": self.target_service,
            "recover_timestamp": self.recover_timestamp,
            "status": "recovered",
        }
