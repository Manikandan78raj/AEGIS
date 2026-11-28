"""Abstract base class for all AEGIS fault injectors."""

from abc import ABC, abstractmethod
from typing import Any

from backend.data_factory.clients.kubernetes import KubernetesClient


class BaseFaultInjector(ABC):
    """Abstract interface defining the fault injection lifecycle."""

    def __init__(
        self,
        target_service: str,
        namespace: str = "boutique",
        k8s_client: KubernetesClient | None = None,
    ) -> None:
        """Initialize base fault injector."""
        self.target_service = target_service
        self.namespace = namespace
        self.k8s_client = k8s_client or KubernetesClient(default_namespace=namespace)
        self.is_active = False
        self.inject_timestamp: float | None = None
        self.recover_timestamp: float | None = None

    @abstractmethod
    def inject(self) -> dict[str, Any]:
        """Inject the fault into the target service."""
        pass

    @abstractmethod
    def recover(self) -> dict[str, Any]:
        """Recover from the injected fault and return service to normal state."""
        pass

    def __enter__(self) -> "BaseFaultInjector":
        """Enter context manager, injecting the fault."""
        self.inject()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        """Exit context manager, safely recovering the fault."""
        self.recover()
