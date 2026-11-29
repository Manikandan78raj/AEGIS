"""Strict Action Whitelist and schemas for AEGIS Remediation (ADR-006).

Defensive Wall 1: Enforces that only 4 safe actions can ever be formulated or executed.
Zero support for delete verbs, pod execs, custom images, or arbitrary YAML.
"""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from backend.rca.topology import BOUTIQUE_SERVICES


class RemediationActionType(StrEnum):
    """Allowed safe remediation action types."""

    RESTART_DEPLOYMENT = "restart_deployment"
    ROLLBACK_DEPLOYMENT = "rollback_deployment"
    SCALE_DEPLOYMENT = "scale_deployment"
    NO_OP = "no_op"


@dataclass
class RemediationAction:
    """Standardized representation of a safe cluster remediation action."""

    action_type: RemediationActionType
    service: str
    parameters: dict[str, Any] = field(default_factory=dict)
    reason: str = ""
    expected_impact: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Convert action to dictionary."""
        return {
            "action_type": self.action_type.value,
            "service": self.service,
            "parameters": self.parameters,
            "reason": self.reason,
            "expected_impact": self.expected_impact,
        }


def validate_remediation_action(action: RemediationAction) -> None:
    """Validate action against strict safety whitelist (Defensive Wall 1).

    Raises:
        ValueError: If action type, target service, or parameters violate safety bounds.
    """
    if not isinstance(action.action_type, RemediationActionType):
        try:
            action.action_type = RemediationActionType(action.action_type)
        except ValueError as err:
            raise ValueError(
                f"Safety violation: unauthorized action type '{action.action_type}'"
            ) from err

    if action.action_type == RemediationActionType.NO_OP:
        return

    # Check target service against known Boutique services
    if action.service not in BOUTIQUE_SERVICES:
        raise ValueError(
            f"Safety violation: unauthorized target service '{action.service}'. "
            f"Must be one of {BOUTIQUE_SERVICES}"
        )

    # Check scaling parameter constraints
    if action.action_type == RemediationActionType.SCALE_DEPLOYMENT:
        replica_delta = action.parameters.get("replica_delta")
        target_replicas = action.parameters.get("target_replicas")

        if replica_delta is not None and replica_delta not in {1, 2}:
            raise ValueError(
                f"Safety violation: scale delta '{replica_delta}' exceeds allowable bounds (+1 or +2 only)"
            )

        if target_replicas is not None and (target_replicas < 1 or target_replicas > 5):
            raise ValueError(
                f"Safety violation: target replicas '{target_replicas}' exceeds allowable bounds [1, 5]"
            )
