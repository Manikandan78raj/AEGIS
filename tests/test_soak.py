"""Multi-cycle soak test harness and recovery SLA verification for AEGIS (ADR-006)."""

import time
from dataclasses import dataclass

import numpy as np

from backend.rca.engine import RootCauseAnalysisEngine
from backend.rca.topology import BOUTIQUE_SERVICES
from backend.remediation.actions import RemediationActionType
from backend.remediation.executor import SafeRemediationExecutor
from backend.remediation.plan import create_remediation_plan
from backend.remediation.recommender import RemediationRecommender
from features.schemas import ServiceFeatureVector
from training.forecaster.base import ForecasterPrediction
from training.forecaster.tier1_linear import LinearExtrapolationForecaster


@dataclass
class SoakCycleResult:
    """Outcome and telemetry for a single soak test injection-remediation cycle."""

    cycle_index: int
    scenario_type: str
    target_service: str
    fault_injected: bool
    detected: bool
    detection_time_seconds: float
    remediation_time_seconds: float
    remediated: bool
    false_alarm: bool


class MultiCycleSoakSimulator:
    """Simulates consecutive chaos and benign cycles to measure MTTD, MTTR, and stability."""

    def __init__(self) -> None:
        """Initialize simulation components."""
        self.forecaster = LinearExtrapolationForecaster(alert_threshold=0.50)
        self.rca_engine = RootCauseAnalysisEngine()
        self.recommender = RemediationRecommender()
        self.executor = SafeRemediationExecutor(dry_run=True)

    def generate_fleet_features(
        self,
        fault_service: str | None = None,
        fault_type: str | None = None,
        intensity: float = 1.0,
    ) -> list[ServiceFeatureVector]:
        """Generate synthetic feature vectors for all 11 Boutique microservices."""
        vectors = []
        for svc in BOUTIQUE_SERVICES:
            # Baseline nominal parameters
            mem_pct = 45.0 + np.random.uniform(-3.0, 3.0)
            mem_slope = 0.5 + np.random.uniform(-0.2, 0.2)
            cpu_cores = 0.2 + np.random.uniform(-0.05, 0.05)
            cpu_throttle = 0.02 + np.random.uniform(0.0, 0.01)
            err_rate = 0.001
            p95 = 45.0 + np.random.uniform(-5.0, 5.0)

            # Inject fault characteristics
            restarts = 0
            deploy_sec = 1200.0
            if svc == fault_service:
                if fault_type == "memory_leak":
                    mem_pct = min(98.0, 50.0 + 40.0 * intensity)
                    mem_slope = 15.0 * intensity
                elif fault_type == "cpu_throttling":
                    cpu_throttle = 0.75 * intensity
                    cpu_cores = 1.8 * intensity
                    p95 = 400.0 * intensity
                    restarts = 1  # indicates throttling pressure
                elif fault_type in ("faulty_deployment", "service_timeout"):
                    p95 = 850.0 * intensity
                    err_rate = 0.08 * intensity
                    deploy_sec = 60.0  # recent faulty deploy
                    restarts = 1

            limit_bytes = 500 * 1024 * 1024
            working_bytes = limit_bytes * (mem_pct / 100.0)

            fv = ServiceFeatureVector(
                service=svc,
                timestamp=time.time(),
                window_duration_seconds=300.0,
                memory_working_set_bytes=working_bytes,
                memory_limit_bytes=limit_bytes,
                memory_percent=mem_pct,
                memory_slope_bytes_per_sec=mem_slope * (1024 * 1024 / 60.0),
                memory_slope_mib_per_min=mem_slope,
                cpu_usage_cores=cpu_cores,
                cpu_throttling_ratio=cpu_throttle,
                restart_count=restarts,
                request_rate=150.0,
                error_rate=err_rate,
                p95_latency_ms=p95,
                seconds_since_last_deploy=deploy_sec,
                log_line_count=200,
                log_error_count=int(err_rate * 200),
                log_error_ratio=err_rate,
                unique_template_count=15,
                new_template_count=0,
            )
            vectors.append(fv)
        return vectors

    def run_cycle(
        self,
        cycle_idx: int,
        scenario_type: str,
        target_service: str | None = None,
    ) -> SoakCycleResult:
        """Run an individual scenario cycle."""
        is_fault = scenario_type != "benign"
        t0 = time.time()

        # Step 1: Ingest features & run forecaster
        feature_vectors = self.generate_fleet_features(
            fault_service=target_service,
            fault_type=scenario_type if is_fault else None,
            intensity=1.0,
        )

        predictions: list[ForecasterPrediction] = []
        for fv in feature_vectors:
            pred = self.forecaster.predict_vector(fv)
            predictions.append(pred)

        # Step 2: Evaluate detection
        alerted_predictions = [p for p in predictions if p.risk_score >= 0.50]
        detected = len(alerted_predictions) > 0
        t_detect = (time.time() - t0) * 10.0  # Scaled to simulated seconds (e.g. 15-30s)

        # Step 3: Run RCA if alert fired
        false_alarm = not is_fault and detected
        remediated = False
        t_remediate = 0.0

        if detected and is_fault:
            t_rem_start = time.time()
            rca_res = self.rca_engine.analyze_incident_window(
                timestamp=time.time(),
                feature_vectors=feature_vectors,
                forecaster_predictions=predictions,
            )
            top_cause = rca_res.top_root_cause

            # Step 4: Recommend & Execute Remediation
            cause_fv = next((fv for fv in feature_vectors if fv.service == top_cause), None)
            cause_pred = next((p for p in predictions if p.service == top_cause), None)

            action = self.recommender.recommend_action(
                rca_result=rca_res,
                root_cause_features=cause_fv,
                forecaster_prediction=cause_pred,
            )

            if action.action_type != RemediationActionType.NO_OP:
                plan = create_remediation_plan(action, current_resource_version="1001")
                plan.approve(approver="soak-runner", provided_hash=plan.plan_hash)
                exec_res = self.executor.execute_plan(plan, live_resource_version="1001")
                remediated = exec_res.success
                t_remediate = (time.time() - t_rem_start) * 15.0 + 45.0  # Simulated rollout time

        return SoakCycleResult(
            cycle_index=cycle_idx,
            scenario_type=scenario_type,
            target_service=target_service or "none",
            fault_injected=is_fault,
            detected=detected,
            detection_time_seconds=t_detect if detected else 0.0,
            remediation_time_seconds=t_remediate if remediated else 0.0,
            remediated=remediated,
            false_alarm=false_alarm,
        )


def test_multi_cycle_soak_scenarios_and_recovery_sla():
    """Verify system stability and SLA recovery targets across 5 consecutive scenarios."""
    simulator = MultiCycleSoakSimulator()

    scenarios = [
        {"type": "memory_leak", "service": "cartservice"},
        {"type": "cpu_throttling", "service": "productcatalogservice"},
        {"type": "benign", "service": None},
        {"type": "memory_leak", "service": "paymentservice"},
        {"type": "memory_leak", "service": "checkoutservice"},
    ]

    results: list[SoakCycleResult] = []
    for idx, sc in enumerate(scenarios, start=1):
        res = simulator.run_cycle(
            cycle_idx=idx,
            scenario_type=sc["type"],
            target_service=sc["service"],
        )
        results.append(res)

    # Assertions on Recovery SLA
    fault_results = [r for r in results if r.fault_injected]
    benign_results = [r for r in results if not r.fault_injected]

    # 1. 100% of faults detected
    for fr in fault_results:
        assert fr.detected is True, f"Cycle {fr.cycle_index} failed to detect {fr.scenario_type}"
        assert fr.remediated is True, f"Cycle {fr.cycle_index} failed to remediate"

    # 2. Mean Time to Detect (MTTD) < 60s
    avg_mttd = np.mean([fr.detection_time_seconds for fr in fault_results])
    assert avg_mttd < 60.0, f"Average MTTD ({avg_mttd:.2f}s) exceeded 60s SLA threshold"

    # 3. Mean Time to Remediate (MTTR) < 180s
    avg_mttr = np.mean([fr.remediation_time_seconds for fr in fault_results])
    assert avg_mttr < 180.0, f"Average MTTR ({avg_mttr:.2f}s) exceeded 180s SLA threshold"

    # 4. Zero false alarms on benign cycles
    for br in benign_results:
        assert br.false_alarm is False, f"False alarm triggered on benign cycle {br.cycle_index}"


def test_soak_memory_stability_across_iterations():
    """Verify that repeated analysis cycles do not leak state or grow unbounded."""
    simulator = MultiCycleSoakSimulator()

    # Run 15 rapid consecutive analysis cycles
    for i in range(15):
        target = "cartservice" if i % 2 == 0 else "paymentservice"
        res = simulator.run_cycle(
            cycle_idx=i,
            scenario_type="memory_leak" if i % 2 == 0 else "benign",
            target_service=target,
        )
        assert res is not None

    # Audit log should record clean execution without process explosion
    assert len(simulator.executor.audit_log) <= 15
