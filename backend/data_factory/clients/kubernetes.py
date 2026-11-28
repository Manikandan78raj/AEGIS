"""Kubernetes cluster interaction client for AEGIS Data Factory.

Safely manages pod inspections, deployment patches, and rollouts strictly
bound to the sandbox environment (Rule 10).
"""

import json
import subprocess
import time
from typing import Any


class KubernetesClient:
    """Safely executes allow-listed operations against the local kind cluster."""

    EXPECTED_CONTEXT = "kind-aegis-local"

    def __init__(
        self,
        default_namespace: str = "boutique",
        verify_context: bool = True,
    ) -> None:
        """Initialize Kubernetes client and verify sandbox cluster context."""
        self.default_namespace = default_namespace
        if verify_context:
            self._verify_context()

    def _verify_context(self) -> None:
        """Ensure the active kubectl context is strictly kind-aegis-local."""
        try:
            res = subprocess.run(
                ["kubectl", "config", "current-context"],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            ctx = res.stdout.strip()
            if ctx != self.EXPECTED_CONTEXT:
                raise RuntimeError(
                    f"Sandbox violation: active context '{ctx}' does not match '{self.EXPECTED_CONTEXT}'"
                )
        except Exception as e:
            raise RuntimeError(f"Failed to verify Kubernetes context: {e}") from e

    def get_pods(self, namespace: str | None = None) -> list[dict[str, Any]]:
        """List pods in the target namespace with JSON output."""
        ns = namespace or self.default_namespace
        res = subprocess.run(
            ["kubectl", "get", "pods", "-n", ns, "-o", "json"],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
        )
        data = json.loads(res.stdout)
        return data.get("items", [])

    def is_cluster_healthy(self, namespace: str | None = None) -> bool:
        """Check if all pods in the namespace are Running and Ready."""
        pods = self.get_pods(namespace)
        if not pods:
            return False

        for pod in pods:
            phase = pod.get("status", {}).get("phase")
            if phase != "Running":
                return False

            # Check readiness of container statuses
            c_statuses = pod.get("status", {}).get("containerStatuses", [])
            if not c_statuses:
                return False
            for cs in c_statuses:
                if not cs.get("ready", False):
                    return False

        return True

    def wait_for_healthy_cluster(
        self,
        namespace: str | None = None,
        timeout: int = 180,
        interval: int = 5,
    ) -> bool:
        """Wait until all pods in the namespace are Running and Ready."""
        start = time.time()
        while time.time() - start < timeout:
            if self.is_cluster_healthy(namespace):
                return True
            time.sleep(interval)
        return False

    def get_pod_names_for_service(
        self,
        service: str,
        namespace: str | None = None,
    ) -> list[str]:
        """Get running pod names for a given service label."""
        ns = namespace or self.default_namespace
        res = subprocess.run(
            [
                "kubectl",
                "get",
                "pods",
                "-n",
                ns,
                "-l",
                f"app={service}",
                "-o",
                "jsonpath={.items[*].metadata.name}",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
        names = res.stdout.strip().split()
        return [n for n in names if n]

    def exec_command(
        self,
        pod_name: str,
        command: list[str],
        namespace: str | None = None,
        container: str | None = None,
    ) -> subprocess.CompletedProcess:
        """Execute a command inside a specific pod."""
        ns = namespace or self.default_namespace
        cmd = ["kubectl", "exec", "-n", ns, pod_name]
        if container:
            cmd.extend(["-c", container])
        cmd.append("--")
        cmd.extend(command)

        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def patch_deployment(
        self,
        deployment: str,
        patch_dict: dict[str, Any],
        namespace: str | None = None,
    ) -> None:
        """Apply a JSON merge patch to a deployment."""
        ns = namespace or self.default_namespace
        patch_json = json.dumps(patch_dict)
        subprocess.run(
            [
                "kubectl",
                "patch",
                "deployment",
                deployment,
                "-n",
                ns,
                "--type=merge",
                "-p",
                patch_json,
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )

    def rollout_restart(
        self,
        deployment: str,
        namespace: str | None = None,
    ) -> None:
        """Trigger a rolling restart of a deployment."""
        ns = namespace or self.default_namespace
        subprocess.run(
            ["kubectl", "rollout", "restart", f"deployment/{deployment}", "-n", ns],
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )

    def rollout_undo(
        self,
        deployment: str,
        namespace: str | None = None,
    ) -> None:
        """Roll back a deployment to its previous revision."""
        ns = namespace or self.default_namespace
        subprocess.run(
            ["kubectl", "rollout", "undo", f"deployment/{deployment}", "-n", ns],
            capture_output=True,
            text=True,
            check=True,
            timeout=20,
        )

    def wait_for_rollout(
        self,
        deployment: str,
        namespace: str | None = None,
        timeout: int = 120,
    ) -> None:
        """Wait for deployment rollout to successfully finish."""
        ns = namespace or self.default_namespace
        subprocess.run(
            [
                "kubectl",
                "rollout",
                "status",
                f"deployment/{deployment}",
                "-n",
                ns,
                f"--timeout={timeout}s",
            ],
            capture_output=True,
            text=True,
            check=True,
            timeout=timeout + 10,
        )
