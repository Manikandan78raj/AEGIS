"""Safe Remediation Executor enforcing Defensive Wall 3 and post-remediation health checks (ADR-006)."""

import time
from dataclasses import dataclass, field
from typing import Any

from backend.data_factory.clients.kubernetes import KubernetesClient
from backend.remediation.actions import RemediationActionType, validate_remediation_action
from backend.remediation.plan import RemediationPlan


@dataclass
class ExecutionResult:
    """Outcome of a remediation plan execution."""

    success: bool
    plan_id: str
    action_type: str
    target_service: str
    executed_at: float
    duration_seconds: float
    message: str
    rollback_triggered: bool = False
    audit_record: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert execution result to dictionary."""
        return {
            "success": self.success,
            "plan_id": self.plan_id,
            "action_type": self.action_type,
            "target_service": self.target_service,
            "executed_at": self.executed_at,
            "duration_seconds": self.duration_seconds,
            "message": self.message,
            "rollback_triggered": self.rollback_triggered,
            "audit_record": self.audit_record,
        }


class SafeRemediationExecutor:
    """Applies approved remediation plans behind strict three-wall safety defenses."""

    def __init__(
        self,
        k8s_client: KubernetesClient | None = None,
        dry_run: bool = False,
    ) -> None:
        """Initialize executor."""
        self.k8s_client = k8s_client
        self.dry_run = dry_run
        self.audit_log: list[dict[str, Any]] = []

    def execute_plan(
        self,
        plan: RemediationPlan,
        live_resource_version: str | None = None,
        auto_rollback_on_failure: bool = True,
    ) -> ExecutionResult:
        """Execute an approved remediation plan under strict defensive preconditions.

        Args:
            plan: The RemediationPlan to execute.
            live_resource_version: Live resourceVersion to check against optimistic lock.
            auto_rollback_on_failure: Whether to apply fallback plan if rollout times out.

        Returns:
            ExecutionResult.
        """
        start_time = time.time()
        svc = plan.action.service
        action_type = plan.action.action_type

        # Wall 1: Re-verify action whitelist
        try:
            validate_remediation_action(plan.action)
        except ValueError as err:
            return self._record_failure(plan, start_time, f"Wall 1 rejection: {err}")

        # Wall 2: Check approval and expiration
        if plan.status != "APPROVED":
            return self._record_failure(
                plan,
                start_time,
                f"Wall 2 rejection: plan status is '{plan.status}', not 'APPROVED'",
            )

        if plan.is_expired():
            plan.status = "EXPIRED"
            return self._record_failure(
                plan, start_time, "Wall 2 rejection: plan has expired (>10 minutes)"
            )

        # Wall 3: Optimistic concurrency lock (resourceVersion verification)
        expected_rv = plan.expected_preconditions.get("resource_version")
        if live_resource_version and expected_rv and live_resource_version != expected_rv:
            return self._record_failure(
                plan,
                start_time,
                f"Wall 3 rejection: concurrency conflict (live resourceVersion '{live_resource_version}' != expected '{expected_rv}')",
            )

        if self.dry_run or not self.k8s_client:
            # Dry-run execution
            plan.status = "EXECUTED"
            plan.executed_at = time.time()
            res = ExecutionResult(
                success=True,
                plan_id=plan.plan_id,
                action_type=action_type.value,
                target_service=svc,
                executed_at=plan.executed_at,
                duration_seconds=time.time() - start_time,
                message=f"[DRY-RUN] Executed {action_type.value} on {svc}",
                rollback_triggered=False,
            )
            self._log_audit(plan, res)
            return res

        # Live cluster execution
        try:
            if action_type == RemediationActionType.RESTART_DEPLOYMENT:
                self.k8s_client.rollout_restart(svc)
            elif action_type == RemediationActionType.ROLLBACK_DEPLOYMENT:
                self.k8s_client.rollout_undo(svc)
            elif action_type == RemediationActionType.SCALE_DEPLOYMENT:
                target_reps = plan.action.parameters.get("target_replicas", 2)
                self.k8s_client.patch_deployment(svc, {"spec": {"replicas": target_reps}})
            elif action_type == RemediationActionType.NO_OP:
                pass

            # Post-check: wait for rollout status
            if action_type != RemediationActionType.NO_OP:
                self.k8s_client.wait_for_rollout(svc, timeout=45)

            plan.status = "EXECUTED"
            plan.executed_at = time.time()
            res = ExecutionResult(
                success=True,
                plan_id=plan.plan_id,
                action_type=action_type.value,
                target_service=svc,
                executed_at=plan.executed_at,
                duration_seconds=time.time() - start_time,
                message=f"Successfully applied {action_type.value} to {svc} and verified rollout health",
            )
            self._log_audit(plan, res)
            return res

        except Exception as e:
            rollback_done = False
            if auto_rollback_on_failure and plan.rollback_action:
                try:
                    if plan.rollback_action.action_type == RemediationActionType.SCALE_DEPLOYMENT:
                        revert_reps = plan.rollback_action.parameters.get("target_replicas", 1)
                        self.k8s_client.patch_deployment(svc, {"spec": {"replicas": revert_reps}})
                        rollback_done = True
                except Exception:
                    pass

            plan.status = "FAILED"
            return self._record_failure(
                plan,
                start_time,
                f"Cluster execution failed: {e}",
                rollback_triggered=rollback_done,
            )

    def _record_failure(
        self,
        plan: RemediationPlan,
        start_time: float,
        message: str,
        rollback_triggered: bool = False,
    ) -> ExecutionResult:
        """Record and log execution failure."""
        res = ExecutionResult(
            success=False,
            plan_id=plan.plan_id,
            action_type=plan.action.action_type.value,
            target_service=plan.action.service,
            executed_at=time.time(),
            duration_seconds=time.time() - start_time,
            message=message,
            rollback_triggered=rollback_triggered,
        )
        self._log_audit(plan, res)
        return res

    def _log_audit(self, plan: RemediationPlan, result: ExecutionResult) -> None:
        """Append audit record for compliance and safety analysis."""
        entry = {
            "plan_id": plan.plan_id,
            "plan_hash": plan.plan_hash,
            "action_type": plan.action.action_type.value,
            "service": plan.action.service,
            "approved_by": plan.approved_by,
            "success": result.success,
            "message": result.message,
            "timestamp": result.executed_at,
        }
        result.audit_record = entry
        self.audit_log.append(entry)
