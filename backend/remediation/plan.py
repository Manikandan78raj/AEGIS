"""Remediation Plan generation and cryptographic SHA-256 hash approval (ADR-006).

Defensive Wall 2: Generates immutable dry-run diffs with a plan hash and 10-minute expiry.
Guarantees human oversight and prevents replay attacks or stale executions.
"""

import hashlib
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

from backend.remediation.actions import (
    RemediationAction,
    RemediationActionType,
    validate_remediation_action,
)


@dataclass
class RemediationPlan:
    """Immutable plan specifying an approved cluster intervention."""

    plan_id: str
    timestamp: float
    expires_at: float
    action: RemediationAction
    expected_preconditions: dict[str, Any]
    dry_run_diff: str
    plan_hash: str
    status: str = (
        "PENDING_APPROVAL"  # PENDING_APPROVAL, APPROVED, EXECUTED, REJECTED, EXPIRED, FAILED
    )
    approved_by: str | None = None
    approval_timestamp: float | None = None
    executed_at: float | None = None
    rollback_action: RemediationAction | None = None

    def is_expired(self, current_time: float | None = None) -> bool:
        """Check if plan has passed its 10-minute validity window."""
        now = current_time if current_time is not None else time.time()
        return now > self.expires_at

    def recalculate_hash(self) -> str:
        """Dynamically recompute SHA-256 hash from current plan fields to detect tampering."""
        rv = self.expected_preconditions.get("resource_version", "1")
        return compute_plan_hash(self.action, rv, self.timestamp, self.dry_run_diff)

    def approve(self, approver: str, provided_hash: str) -> None:
        """Approve the plan if the provided hash matches and plan is not expired."""
        if self.is_expired():
            self.status = "EXPIRED"
            raise ValueError("Plan approval failed: plan has expired (>10 minutes)")

        current_hash = self.recalculate_hash()
        if provided_hash != current_hash or provided_hash != self.plan_hash:
            raise ValueError(
                f"Plan approval failed: hash mismatch. Provided '{provided_hash}', expected '{current_hash}'"
            )

        self.status = "APPROVED"
        self.approved_by = approver
        self.approval_timestamp = time.time()

    def to_dict(self) -> dict[str, Any]:
        """Convert plan to dictionary."""
        return {
            "plan_id": self.plan_id,
            "timestamp": self.timestamp,
            "expires_at": self.expires_at,
            "action": self.action.to_dict(),
            "expected_preconditions": self.expected_preconditions,
            "dry_run_diff": self.dry_run_diff,
            "plan_hash": self.plan_hash,
            "status": self.status,
            "approved_by": self.approved_by,
            "approval_timestamp": self.approval_timestamp,
            "executed_at": self.executed_at,
            "rollback_action": self.rollback_action.to_dict() if self.rollback_action else None,
        }


def _generate_dry_run_diff(action: RemediationAction, current_replicas: int) -> str:
    """Generate a clean unified diff for human inspection."""
    svc = action.service
    if action.action_type == RemediationActionType.RESTART_DEPLOYMENT:
        return (
            f"--- deployment/{svc} (live)\n"
            f"+++ deployment/{svc} (remediated)\n"
            f"@@ spec.template.metadata.annotations @@\n"
            f"+ kubectl.kubernetes.io/restartedAt: <execution_timestamp>\n"
        )
    elif action.action_type == RemediationActionType.ROLLBACK_DEPLOYMENT:
        return (
            f"--- deployment/{svc} (current revision)\n"
            f"+++ deployment/{svc} (reverted revision)\n"
            f"@@ deployment rollout @@\n"
            f"- image: {svc}:unhealthy\n"
            f"+ image: {svc}:stable_previous\n"
        )
    elif action.action_type == RemediationActionType.SCALE_DEPLOYMENT:
        target = action.parameters.get("target_replicas", current_replicas + 1)
        return (
            f"--- deployment/{svc} (live)\n"
            f"+++ deployment/{svc} (remediated)\n"
            f"@@ spec.replicas @@\n"
            f"- replicas: {current_replicas}\n"
            f"+ replicas: {target}\n"
        )
    return "No changes (NO_OP)"


def compute_plan_hash(
    action: RemediationAction,
    resource_version: str,
    timestamp: float,
    dry_run_diff: str = "",
) -> str:
    """Compute deterministic cryptographic SHA-256 hash for the plan."""
    payload = {
        "action_type": action.action_type.value,
        "service": action.service,
        "parameters": action.parameters,
        "resource_version": str(resource_version),
        "timestamp": float(timestamp),
        "dry_run_diff": str(dry_run_diff),
    }
    encoded = json.dumps(payload, sort_keys=True).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def create_remediation_plan(
    action: RemediationAction,
    current_resource_version: str = "1",
    current_replicas: int = 1,
    timestamp: float | None = None,
    expiry_seconds: float = 600.0,
) -> RemediationPlan:
    """Create a validated RemediationPlan with dry-run diff and cryptographic hash."""
    # Defensive Wall 1: Whitelist check
    validate_remediation_action(action)

    ts = timestamp if timestamp is not None else time.time()
    expires_at = ts + expiry_seconds
    plan_id = str(uuid.uuid4())

    diff = _generate_dry_run_diff(action, current_replicas)
    plan_hash = compute_plan_hash(action, current_resource_version, ts, diff)

    preconditions = {
        "resource_version": str(current_resource_version),
        "current_replicas": current_replicas,
    }

    # Formulate safe rollback fallback action if this action fails
    rollback_action = None
    if action.action_type == RemediationActionType.SCALE_DEPLOYMENT:
        rollback_action = RemediationAction(
            action_type=RemediationActionType.SCALE_DEPLOYMENT,
            service=action.service,
            parameters={"replica_delta": -1, "target_replicas": current_replicas},
            reason="Rollback scaling back to initial replica count",
        )
    elif action.action_type == RemediationActionType.ROLLBACK_DEPLOYMENT:
        rollback_action = RemediationAction(
            action_type=RemediationActionType.NO_OP,
            service=action.service,
            reason="Rollback failure requires manual inspection",
        )

    return RemediationPlan(
        plan_id=plan_id,
        timestamp=ts,
        expires_at=expires_at,
        action=action,
        expected_preconditions=preconditions,
        dry_run_diff=diff,
        plan_hash=plan_hash,
        status="PENDING_APPROVAL",
        rollback_action=rollback_action,
    )
