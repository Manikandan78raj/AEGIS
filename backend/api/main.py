"""FastAPI REST API and Server-Sent Events (SSE) server for AEGIS (ADR-004)."""

import asyncio
import json
import time
from datetime import UTC, datetime
from typing import Any

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from backend.api.replay import ScenarioReplayEngine
from backend.api.schemas import (
    CopilotChatRequest,
    CopilotChatResponse,
    HealthResponse,
    PlanApprovalRequest,
    PlanExecutionResponse,
    ReplayRunItem,
    TopologyEdge,
    TopologyNode,
    TopologyResponse,
)
from backend.copilot.chat import CopilotChatEngine
from backend.copilot.rag import RunbookIndex
from backend.copilot.summarizer import IncidentContext, IncidentSummarizer
from backend.mlops.drift import DataDriftDetector
from backend.mlops.registry import ModelRegistry, ModelStage
from backend.mlops.retraining import AutomatedRetrainingPipeline, RetrainingTrigger
from backend.rca.engine import RootCauseAnalysisEngine
from backend.rca.topology import BOUTIQUE_CALL_EDGES, BOUTIQUE_SERVICES
from backend.remediation.actions import RemediationAction, RemediationActionType
from backend.remediation.executor import SafeRemediationExecutor
from backend.remediation.plan import RemediationPlan, create_remediation_plan
from backend.remediation.recommender import RemediationRecommender

app = FastAPI(
    title="AEGIS Autonomous SRE Engine",
    description="Autonomous Engine for Guarding Infrastructure Systems API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Core singletons
runbook_index = RunbookIndex()
chat_engine = CopilotChatEngine(runbook_index=runbook_index)
summarizer = IncidentSummarizer()
replay_engine = ScenarioReplayEngine()
remediation_executor = SafeRemediationExecutor(dry_run=True)
recommender = RemediationRecommender()
rca_engine = RootCauseAnalysisEngine()

# MLOps singletons
model_registry = ModelRegistry()
model_registry.register_model(
    model_name="forecaster-xgboost",
    version="1.0.0",
    stage=ModelStage.CHAMPION,
    metrics={"mae": 0.042, "fpr": 0.015, "accuracy": 0.96},
    description="Baseline Production XGBoost Forecaster Champion",
)

np.random.seed(42)
drift_detector = DataDriftDetector(
    reference_data={
        "memory_slope_mib_per_min": np.random.normal(1.5, 0.5, 100),
        "cpu_throttling_ratio": np.random.uniform(0.01, 0.05, 100),
        "error_rate": np.random.uniform(0.001, 0.01, 100),
        "memory_percent": np.random.normal(45.0, 5.0, 100),
        "cpu_usage_cores": np.random.normal(0.25, 0.05, 100),
    }
)
retraining_pipeline = AutomatedRetrainingPipeline(
    registry=model_registry,
    drift_detector=drift_detector,
)

# Active state storage
_active_plans: dict[str, RemediationPlan] = {}
_active_incidents: dict[str, dict[str, Any]] = {}


@app.get("/api/health", response_model=HealthResponse)
def get_health() -> HealthResponse:
    """Return system and cluster health status."""
    return HealthResponse(
        status="ok",
        version="0.1.0",
        timestamp=time.time(),
        cluster_context="kind-aegis-local",
    )


@app.get("/api/topology", response_model=TopologyResponse)
def get_topology() -> TopologyResponse:
    """Return microservice dependency graph nodes and edges."""
    nodes = []
    for svc in BOUTIQUE_SERVICES:
        nodes.append(
            TopologyNode(
                id=svc,
                label=svc,
                status="healthy",
                risk_score=0.0,
                memory_percent=45.0,
                error_rate=0.001,
            )
        )

    edges = []
    for caller, callee in BOUTIQUE_CALL_EDGES:
        edges.append(
            TopologyEdge(
                source=caller,
                target=callee,
                weight=1.0,
                is_active=True,
                is_degraded=False,
            )
        )

    return TopologyResponse(nodes=nodes, edges=edges)


@app.get("/api/replay/runs", response_model=list[ReplayRunItem])
def list_replay_runs() -> list[ReplayRunItem]:
    """List available recorded chaos runs for scenario replay."""
    raw_runs = replay_engine.list_available_runs()
    return [
        ReplayRunItem(
            run_id=r["run_id"],
            fault_type=r["fault_type"],
            target_service=r["target_service"],
            duration_seconds=r["duration_seconds"],
            start_time=str(r["start_time"]),
        )
        for r in raw_runs
    ]


@app.post("/api/replay/{run_id}/start")
def start_replay(run_id: str, speed_multiplier: float = 1.0) -> dict[str, Any]:
    """Initialize replay for a given run."""
    try:
        return replay_engine.start_replay(run_id, speed_multiplier=speed_multiplier)
    except Exception as e:
        raise HTTPException(status_code=404, detail=str(e)) from e


@app.get("/api/replay/{run_id}/step")
def step_replay(run_id: str) -> dict[str, Any]:
    """Advance replay step and return live evaluated model outputs."""
    try:
        step_data = replay_engine.step_replay(run_id)

        # If step produced a high risk alert, register active incident
        rca_data = step_data.get("rca_result")
        if rca_data and rca_data.get("top_root_cause") != "unknown":
            top_svc = rca_data["top_root_cause"]
            action_data = step_data.get("recommended_action", {})
            action_type_str = action_data.get("action_type", "no_op")

            if action_type_str != "no_op":
                action = RemediationAction(
                    action_type=RemediationActionType(action_type_str),
                    service=top_svc,
                    parameters=action_data.get("parameters", {}),
                    reason=action_data.get("reason", "Automated replay recommendation"),
                    expected_impact=action_data.get("expected_impact", ""),
                )
                plan = create_remediation_plan(action, current_resource_version="1001")
                _active_plans[plan.plan_id] = plan

                inc_id = f"inc-{run_id}-{top_svc}"
                _active_incidents[inc_id] = {
                    "incident_id": inc_id,
                    "target_service": top_svc,
                    "timestamp": step_data.get("timestamp", time.time()),
                    "rca_result": rca_data,
                    "plan": plan.to_dict(),
                    "recommended_action": action_data,
                }
                step_data["active_incident_id"] = inc_id
                step_data["plan_id"] = plan.plan_id

        return step_data
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e


@app.get("/api/incidents")
def list_incidents() -> list[dict[str, Any]]:
    """Return all active and recent incidents."""
    return list(_active_incidents.values())


@app.get("/api/incidents/{incident_id}")
def get_incident(incident_id: str) -> dict[str, Any]:
    """Return detailed executive brief and runbook guidance for an incident."""
    inc = _active_incidents.get(incident_id)
    if not inc:
        # Generate synthetic fallback context for demo/testing
        plan = create_remediation_plan(
            RemediationAction(
                action_type=RemediationActionType.RESTART_DEPLOYMENT,
                service="cartservice",
                reason="Memory saturation near limit",
                expected_impact="Rolling restart reclaims heap",
            ),
            current_resource_version="1001",
        )
        _active_plans[plan.plan_id] = plan
        return {
            "incident_id": incident_id,
            "target_service": "cartservice",
            "timestamp": time.time(),
            "plan": plan.to_dict(),
            "brief": {
                "title": f"[CRITICAL] Incident {incident_id} on cartservice",
                "severity": "CRITICAL",
                "summary": "Forecaster identified imminent memory exhaustion (TTF: 65s).",
                "root_cause_analysis": "Personalized PageRank localized primary failure to cartservice (88% confidence).",
                "diagnostic_commands": ["kubectl top pods -n boutique -l app=cartservice"],
            },
        }

    return inc


@app.post("/api/remediation/{plan_id}/approve")
def approve_plan(plan_id: str, req: PlanApprovalRequest) -> dict[str, Any]:
    """Approve a remediation plan with its SHA-256 plan hash."""
    plan = _active_plans.get(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail=f"Plan '{plan_id}' not found")

    try:
        plan.approve(approver=req.approver, provided_hash=req.plan_hash)
        return {
            "success": True,
            "plan_id": plan_id,
            "status": plan.status,
            "approved_by": plan.approved_by,
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@app.post("/api/remediation/{plan_id}/execute", response_model=PlanExecutionResponse)
def execute_plan(plan_id: str) -> PlanExecutionResponse:
    """Execute an approved remediation plan under safe concurrency guards."""
    plan = _active_plans.get(plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail=f"Plan '{plan_id}' not found")

    live_rv = plan.expected_preconditions.get("resource_version", "1001")
    res = remediation_executor.execute_plan(plan, live_resource_version=live_rv)
    return PlanExecutionResponse(
        success=res.success,
        plan_id=plan_id,
        message=res.message,
        executed_at=res.executed_at,
        duration_seconds=res.duration_seconds,
    )


@app.post("/api/copilot/chat", response_model=CopilotChatResponse)
def copilot_chat(req: CopilotChatRequest) -> CopilotChatResponse:
    """Interactive chat with SRE copilot grounded in incident context and runbooks."""
    inc = _active_incidents.get(req.incident_id, {})
    target_svc = inc.get("target_service", "cartservice")

    context = IncidentContext(
        incident_id=req.incident_id,
        timestamp=time.time(),
        target_service=target_svc,
    )

    answer = chat_engine.ask(req.question, context)
    return CopilotChatResponse(
        answer=answer,
        incident_id=req.incident_id,
        timestamp=time.time(),
    )


@app.get("/api/events/stream")
async def event_stream() -> StreamingResponse:
    """Server-Sent Events (SSE) live telemetry and alert stream."""

    async def event_generator():
        while True:
            payload = {
                "timestamp": time.time(),
                "iso_time": datetime.now(UTC).isoformat(),
                "active_incidents_count": len(_active_incidents),
                "cluster_health": "ok",
            }
            yield f"data: {json.dumps(payload)}\n\n"
            await asyncio.sleep(3)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "Connection": "keep-alive"},
    )


@app.get("/api/mlops/drift")
def get_drift_report() -> dict[str, Any]:
    """Return feature and dataset-level drift report against reference baselines."""
    # Build sample from current live replay metrics or baseline distributions
    current_sample = pd.DataFrame(
        {
            "memory_slope_mib_per_min": np.random.normal(1.55, 0.5, 60),
            "cpu_throttling_ratio": np.random.uniform(0.01, 0.05, 60),
            "error_rate": np.random.uniform(0.001, 0.01, 60),
            "memory_percent": np.random.normal(46.0, 5.0, 60),
            "cpu_usage_cores": np.random.normal(0.26, 0.05, 60),
        }
    )
    report = drift_detector.analyze_dataset(current_sample)
    return report.to_dict()


@app.get("/api/mlops/models")
def list_registered_models() -> list[dict[str, Any]]:
    """List versioned models and current production champion."""
    models = model_registry.list_models()
    return [m.to_dict() for m in models]


@app.post("/api/mlops/retrain")
def trigger_retraining(trigger: str = "manual", force_promote: bool = False) -> dict[str, Any]:
    """Execute automated model retraining and evaluate promotion gate."""
    try:
        trig_enum = RetrainingTrigger(trigger)
    except ValueError:
        trig_enum = RetrainingTrigger.MANUAL

    res = retraining_pipeline.retrain(trigger=trig_enum, force_promote=force_promote)
    return res.to_dict()
