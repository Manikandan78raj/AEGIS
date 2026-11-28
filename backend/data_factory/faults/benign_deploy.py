"""Benign deployment fault injector for AEGIS."""

import time
from typing import Any

from backend.data_factory.faults.base import BaseFaultInjector


class BenignDeployFaultInjector(BaseFaultInjector):
    """Simulates a harmless configuration change or rolling restart with zero faults.

    Enforces ADR-007: prevents models from falsely correlating recent deployments
    with failure events.
    """

    def __init__(
        self,
        target_service: str = "frontend",
        namespace: str = "boutique",
        k8s_client: Any = None,
    ) -> None:
        """Initialize benign deploy injector."""
        super().__init__(
            target_service=target_service,
            namespace=namespace,
            k8s_client=k8s_client,
        )

    def inject(self) -> dict[str, Any]:
        """Perform a harmless rolling restart of the target service."""
        self.inject_timestamp = time.time()
        self.is_active = True

        patch = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": {
                            "aegis.io/benign-deploy-timestamp": str(self.inject_timestamp),
                        }
                    }
                }
            }
        }
        self.k8s_client.patch_deployment(self.target_service, patch, namespace=self.namespace)
        self.k8s_client.wait_for_rollout(self.target_service, namespace=self.namespace, timeout=60)

        return {
            "fault_type": "benign_deploy",
            "target_service": self.target_service,
            "inject_timestamp": self.inject_timestamp,
        }

    def recover(self) -> dict[str, Any]:
        """No action needed for benign deploy."""
        self.recover_timestamp = time.time()
        self.is_active = False

        return {
            "fault_type": "benign_deploy",
            "target_service": self.target_service,
            "recover_timestamp": self.recover_timestamp,
            "status": "recovered",
        }
