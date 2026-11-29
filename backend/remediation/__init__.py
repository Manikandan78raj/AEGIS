"""Safe Remediation Pipeline for AEGIS (ADR-005 & ADR-006).

Implements three-wall defense architecture:
1. Strict Action Whitelist (restart, rollback, scale +1/+2, no_op)
2. Plan-Hash cryptographic approval with 10-minute expiry
3. Kubernetes resourceVersion optimistic concurrency lock & automated rollback
"""

from backend.remediation.actions import (
    RemediationAction,
    RemediationActionType,
    validate_remediation_action,
)
from backend.remediation.executor import ExecutionResult, SafeRemediationExecutor
from backend.remediation.plan import (
    RemediationPlan,
    compute_plan_hash,
    create_remediation_plan,
)
from backend.remediation.recommender import RemediationRecommender

__all__ = [
    "RemediationActionType",
    "RemediationAction",
    "validate_remediation_action",
    "RemediationRecommender",
    "RemediationPlan",
    "create_remediation_plan",
    "compute_plan_hash",
    "ExecutionResult",
    "SafeRemediationExecutor",
]
