"""Unit tests for Phase 5: AEGIS Safe Remediation Pipeline (ADR-005 & ADR-006).

Tests action whitelist validation, recommender policies, plan generation with SHA-256 hash,
approval authorization, plan expiry, optimistic concurrency locking, and execution safety.
"""

import time

import pytest

from backend.rca.engine import RCAResult
from backend.remediation.actions import (
    RemediationAction,
    RemediationActionType,
    validate_remediation_action,
)
from backend.remediation.executor import SafeRemediationExecutor
from backend.remediation.plan import create_remediation_plan
from backend.remediation.recommender import RemediationRecommender
from features.schemas import ServiceFeatureVector


def test_action_whitelist_validation():
    """Verify Defensive Wall 1: strictly allowed actions pass while violations are blocked."""
    # 1. Valid actions pass
    valid_restart = RemediationAction(
        action_type=RemediationActionType.RESTART_DEPLOYMENT,
        service="cartservice",
    )
    validate_remediation_action(valid_restart)

    valid_scale = RemediationAction(
        action_type=RemediationActionType.SCALE_DEPLOYMENT,
        service="frontend",
        parameters={"replica_delta": 1, "target_replicas": 2},
    )
    validate_remediation_action(valid_scale)

    valid_noop = RemediationAction(
        action_type=RemediationActionType.NO_OP,
        service="unknown",
    )
    validate_remediation_action(valid_noop)

    # 2. Unauthorized action type rejected
    with pytest.raises(ValueError, match="unauthorized action type"):
        invalid_type = RemediationAction(
            action_type="delete_deployment",  # type: ignore
            service="cartservice",
        )
        validate_remediation_action(invalid_type)

    # 3. Unauthorized service name rejected
    with pytest.raises(ValueError, match="unauthorized target service"):
        invalid_svc = RemediationAction(
            action_type=RemediationActionType.RESTART_DEPLOYMENT,
            service="kube-system-apiserver",
        )
        validate_remediation_action(invalid_svc)

    # 4. Excessive scale delta rejected
    with pytest.raises(ValueError, match="exceeds allowable bounds"):
        invalid_scale_delta = RemediationAction(
            action_type=RemediationActionType.SCALE_DEPLOYMENT,
            service="cartservice",
            parameters={"replica_delta": 4},
        )
        validate_remediation_action(invalid_scale_delta)

    # 5. Target replicas > 5 rejected
    with pytest.raises(ValueError, match="exceeds allowable bounds"):
        invalid_target_reps = RemediationAction(
            action_type=RemediationActionType.SCALE_DEPLOYMENT,
            service="cartservice",
            parameters={"replica_delta": 1, "target_replicas": 10},
        )
        validate_remediation_action(invalid_target_reps)


def test_recommender_policy_memory_leak():
    """Verify recommender prescribes RESTART_DEPLOYMENT for memory leaks."""
    recommender = RemediationRecommender()
    rca = RCAResult(
        timestamp=1700000000.0,
        top_root_cause="cartservice",
        confidence=0.85,
        ranked_candidates=[("cartservice", 0.70)],
    )
    feats = ServiceFeatureVector(
        timestamp=1700000000.0,
        service="cartservice",
        window_duration_seconds=300.0,
        memory_working_set_bytes=240 * 1024 * 1024,
        memory_limit_bytes=250 * 1024 * 1024,
        memory_percent=96.0,
        memory_slope_bytes_per_sec=400_000.0,
        memory_slope_mib_per_min=22.8,
        cpu_usage_cores=0.20,
        cpu_throttling_ratio=0.0,
        restart_count=1,
        request_rate=20.0,
        error_rate=0.01,
        p95_latency_ms=25.0,
        seconds_since_last_deploy=3600.0,
    )

    action = recommender.recommend_action(rca, root_cause_features=feats)
    assert action.action_type == RemediationActionType.RESTART_DEPLOYMENT
    assert action.service == "cartservice"
    assert "Memory saturation" in action.reason


def test_recommender_policy_bad_recent_deploy():
    """Verify recommender prescribes ROLLBACK_DEPLOYMENT for incidents right after deployment."""
    recommender = RemediationRecommender()
    rca = RCAResult(
        timestamp=1700000000.0,
        top_root_cause="paymentservice",
        confidence=0.90,
        ranked_candidates=[("paymentservice", 0.75)],
    )
    feats = ServiceFeatureVector(
        timestamp=1700000000.0,
        service="paymentservice",
        window_duration_seconds=300.0,
        memory_working_set_bytes=100 * 1024 * 1024,
        memory_limit_bytes=250 * 1024 * 1024,
        memory_percent=40.0,
        memory_slope_bytes_per_sec=0.0,
        memory_slope_mib_per_min=0.0,
        cpu_usage_cores=0.15,
        cpu_throttling_ratio=0.0,
        restart_count=0,
        request_rate=20.0,
        error_rate=0.25,
        p95_latency_ms=120.0,
        seconds_since_last_deploy=180.0,  # 3 minutes ago
    )

    action = recommender.recommend_action(rca, root_cause_features=feats)
    assert action.action_type == RemediationActionType.ROLLBACK_DEPLOYMENT
    assert action.service == "paymentservice"
    assert "correlated with incident onset" in action.reason


def test_recommender_policy_cpu_throttling():
    """Verify recommender prescribes SCALE_DEPLOYMENT for CPU throttling."""
    recommender = RemediationRecommender()
    rca = RCAResult(
        timestamp=1700000000.0,
        top_root_cause="frontend",
        confidence=0.80,
        ranked_candidates=[("frontend", 0.65)],
    )
    feats = ServiceFeatureVector(
        timestamp=1700000000.0,
        service="frontend",
        window_duration_seconds=300.0,
        memory_working_set_bytes=100 * 1024 * 1024,
        memory_limit_bytes=250 * 1024 * 1024,
        memory_percent=40.0,
        memory_slope_bytes_per_sec=0.0,
        memory_slope_mib_per_min=0.0,
        cpu_usage_cores=0.95,
        cpu_throttling_ratio=0.65,
        restart_count=0,
        request_rate=80.0,
        error_rate=0.02,
        p95_latency_ms=550.0,
        seconds_since_last_deploy=3600.0,
    )

    action = recommender.recommend_action(rca, root_cause_features=feats, current_replicas=1)
    assert action.action_type == RemediationActionType.SCALE_DEPLOYMENT
    assert action.service == "frontend"
    assert action.parameters["replica_delta"] == 1
    assert action.parameters["target_replicas"] == 2


def test_recommender_low_confidence_noop():
    """Verify recommender holds intervention and outputs NO_OP when confidence is low."""
    recommender = RemediationRecommender(confidence_threshold=0.20)
    rca = RCAResult(
        timestamp=1700000000.0,
        top_root_cause="shippingservice",
        confidence=0.08,
        ranked_candidates=[("shippingservice", 0.22), ("paymentservice", 0.21)],
    )

    action = recommender.recommend_action(rca)
    assert action.action_type == RemediationActionType.NO_OP
    assert "below threshold" in action.reason


def test_plan_hash_and_approval():
    """Verify Defensive Wall 2: Plan creation, cryptographic hashing, and approval workflow."""
    action = RemediationAction(
        action_type=RemediationActionType.RESTART_DEPLOYMENT,
        service="cartservice",
    )
    plan = create_remediation_plan(action, current_resource_version="45021", current_replicas=1)

    assert plan.status == "PENDING_APPROVAL"
    assert len(plan.plan_hash) == 64  # SHA-256 hex string
    assert "deployment/cartservice" in plan.dry_run_diff

    # Approval with bad hash raises ValueError
    with pytest.raises(ValueError, match="hash mismatch"):
        plan.approve("oncall-sre", "invalid-hash-12345")

    # Approval with valid hash succeeds
    plan.approve("oncall-sre", plan.plan_hash)
    assert plan.status == "APPROVED"
    assert plan.approved_by == "oncall-sre"


def test_plan_expiration():
    """Verify Defensive Wall 2: Plans expire after 10 minutes and reject approval/execution."""
    action = RemediationAction(
        action_type=RemediationActionType.RESTART_DEPLOYMENT,
        service="cartservice",
    )
    # Plan created with timestamp 1000s in the past
    past_ts = time.time() - 700.0
    plan = create_remediation_plan(action, timestamp=past_ts, expiry_seconds=600.0)

    assert plan.is_expired()
    with pytest.raises(ValueError, match="plan has expired"):
        plan.approve("oncall-sre", plan.plan_hash)

    executor = SafeRemediationExecutor(dry_run=True)
    plan.status = "APPROVED"  # Force status to test executor expiration check
    result = executor.execute_plan(plan)
    assert not result.success
    assert "plan has expired" in result.message


def test_executor_dry_run_execution():
    """Verify SafeRemediationExecutor dry-run execution flow and audit recording."""
    executor = SafeRemediationExecutor(dry_run=True)
    action = RemediationAction(
        action_type=RemediationActionType.SCALE_DEPLOYMENT,
        service="frontend",
        parameters={"replica_delta": 1, "target_replicas": 2},
    )
    plan = create_remediation_plan(action, current_resource_version="1001", current_replicas=1)
    plan.approve("lead-sre", plan.plan_hash)

    result = executor.execute_plan(plan, live_resource_version="1001")
    assert result.success
    assert plan.status == "EXECUTED"
    assert len(executor.audit_log) == 1
    assert executor.audit_log[0]["plan_id"] == plan.plan_id


def test_executor_concurrency_lock_rejection():
    """Verify Defensive Wall 3: Concurrency conflict (resourceVersion change) blocks execution."""
    executor = SafeRemediationExecutor(dry_run=True)
    action = RemediationAction(
        action_type=RemediationActionType.RESTART_DEPLOYMENT,
        service="cartservice",
    )
    plan = create_remediation_plan(action, current_resource_version="1001", current_replicas=1)
    plan.approve("lead-sre", plan.plan_hash)

    # Live cluster resourceVersion changed to 1005 (e.g. concurrent deployment or manual edit)
    result = executor.execute_plan(plan, live_resource_version="1005")
    assert not result.success
    assert "Wall 3 rejection: concurrency conflict" in result.message
    assert plan.status != "EXECUTED"
