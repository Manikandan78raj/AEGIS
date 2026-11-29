"""Unit tests for Phase 6: AEGIS LLM Copilot and Runbook RAG Pipeline (ADR-001).

Tests runbook chunking, semantic RAG retrieval, incident brief synthesis,
source citations, and interactive operator Q&A grounding.
"""

import pytest

from backend.copilot.chat import CopilotChatEngine
from backend.copilot.rag import RunbookIndex
from backend.copilot.summarizer import (
    IncidentContext,
    IncidentSummarizer,
)
from backend.rca.engine import RCAResult
from backend.remediation.actions import RemediationAction, RemediationActionType
from backend.remediation.plan import create_remediation_plan
from training.forecaster.base import ForecasterPrediction
from training.log_anomaly.base import LogAnomalyPrediction


@pytest.fixture
def runbook_index() -> RunbookIndex:
    """Fixture providing initialized RunbookIndex."""
    index = RunbookIndex()
    assert index.is_indexed
    return index


def test_runbook_index_building_and_chunking(runbook_index: RunbookIndex):
    """Verify runbooks are loaded, chunked by header, and commands extracted."""
    assert len(runbook_index.chunks) >= 12  # At least 3-4 sections per runbook across 4 files

    # Verify memory leak runbook chunks exist
    mem_chunks = [c for c in runbook_index.chunks if c.runbook_name == "memory_leak_oom"]
    assert len(mem_chunks) >= 3

    diag_chunk = next(c for c in mem_chunks if "Diagnostic" in c.section_title)
    assert len(diag_chunk.diagnostic_commands) >= 2
    assert any("kubectl top pods" in cmd for cmd in diag_chunk.diagnostic_commands)


def test_runbook_rag_search_relevance(runbook_index: RunbookIndex):
    """Verify semantic vector search retrieves the correct domain runbook."""
    # 1. Memory leak query
    mem_results = runbook_index.search("memory leak oomkilled heap growth exit code 137", top_k=2)
    assert len(mem_results) > 0
    assert mem_results[0][0].runbook_name == "memory_leak_oom"
    assert mem_results[0][1] > 0.10

    # 2. CPU throttling query
    cpu_results = runbook_index.search(
        "high cpu throttling latency saturation 504 gateway timeout", top_k=2
    )
    assert len(cpu_results) > 0
    assert cpu_results[0][0].runbook_name == "cpu_throttling_saturation"

    # 3. Bad deployment query
    deploy_results = runbook_index.search(
        "recent bad deployment rollback crashloopbackoff", top_k=2
    )
    assert len(deploy_results) > 0
    assert deploy_results[0][0].runbook_name == "failed_deployment_rollout"

    # 4. Dependency latency query
    dep_results = runbook_index.search("downstream gRPC deadline exceeded timeout cascade", top_k=2)
    assert len(dep_results) > 0
    assert dep_results[0][0].runbook_name == "dependency_network_latency"


def test_incident_summarizer_brief_generation(runbook_index: RunbookIndex):
    """Verify IncidentSummarizer produces structured brief with severity and citations."""
    summarizer = IncidentSummarizer()
    ts = 1700000000.0

    # RAG search for relevant runbooks
    rag_chunks = runbook_index.search("cartservice memory leak oomkilled restart", top_k=2)

    action = RemediationAction(
        action_type=RemediationActionType.RESTART_DEPLOYMENT,
        service="cartservice",
        reason="Memory leak near limit",
        expected_impact="Rolling restart clears leaked memory",
    )
    plan = create_remediation_plan(action, current_resource_version="101")

    context = IncidentContext(
        incident_id="inc-20261129-001",
        timestamp=ts,
        target_service="cartservice",
        forecaster_alert=ForecasterPrediction(
            service="cartservice",
            timestamp=ts,
            risk_score=0.96,
            is_alert=True,
            predicted_time_to_failure_seconds=75.0,  # <= 120s -> CRITICAL
            alert_reason="memory leak near limit",
            model_name="xgb",
            model_tier="tier2_xgboost",
        ),
        log_anomaly=LogAnomalyPrediction(
            service="cartservice",
            timestamp=ts,
            anomaly_score=0.85,
            is_anomaly=True,
            novel_templates=["fatal: out of memory allocating thread pool"],
            top_contributing_templates=[],
            explanation="Novel error template",
        ),
        rca_result=RCAResult(
            timestamp=ts,
            top_root_cause="cartservice",
            confidence=0.88,
            ranked_candidates=[("cartservice", 0.72), ("checkoutservice", 0.18)],
            symptom_services=["frontend", "checkoutservice"],
            evidence={"cartservice": ["Memory critical: 96% limit", "Rapid memory leak"]},
        ),
        remediation_plan=plan,
        relevant_runbooks=rag_chunks,
    )

    brief = summarizer.generate_brief(context)

    assert brief.incident_id == "inc-20261129-001"
    assert brief.severity == "CRITICAL"
    assert "cartservice" in brief.title
    assert "75s" in brief.summary
    assert "Personalized PageRank" in brief.root_cause_analysis
    assert len(brief.runbook_guidance) > 0
    assert "source_file" in brief.runbook_guidance[0]
    assert "citation" in brief.runbook_guidance[0]
    assert brief.remediation_summary["action_type"] == "restart_deployment"
    assert len(brief.remediation_summary["plan_hash"]) == 64
    assert len(brief.diagnostic_commands) > 0


def test_copilot_chat_engine_grounded_qa(runbook_index: RunbookIndex):
    """Verify CopilotChatEngine answers operator queries grounded in incident state."""
    chat = CopilotChatEngine(runbook_index=runbook_index)
    ts = 1700000000.0

    action = RemediationAction(
        action_type=RemediationActionType.RESTART_DEPLOYMENT,
        service="cartservice",
        reason="Memory leak detected",
        expected_impact="Rolling restart reclaims heap",
    )
    plan = create_remediation_plan(action, current_resource_version="101")

    context = IncidentContext(
        incident_id="inc-test",
        timestamp=ts,
        target_service="cartservice",
        forecaster_alert=ForecasterPrediction(
            service="cartservice",
            timestamp=ts,
            risk_score=0.92,
            is_alert=True,
            predicted_time_to_failure_seconds=110.0,
            alert_reason="memory leak",
            model_name="lstm",
            model_tier="tier3_lstm",
        ),
        log_anomaly=LogAnomalyPrediction(
            service="cartservice",
            timestamp=ts,
            anomaly_score=0.80,
            is_anomaly=True,
            novel_templates=["NullPointerException in CartHandler"],
            top_contributing_templates=[],
            explanation="Novel exception",
        ),
        rca_result=RCAResult(
            timestamp=ts,
            top_root_cause="cartservice",
            confidence=0.85,
            ranked_candidates=[("cartservice", 0.70)],
            symptom_services=["frontend"],
            evidence={"cartservice": ["Memory critical: 92%"]},
        ),
        remediation_plan=plan,
    )

    # 1. Ask about root cause
    rc_answer = chat.ask("Who is the root cause?", context)
    assert "**cartservice**" in rc_answer
    assert "85.0%" in rc_answer

    # 2. Ask about time to failure
    ttf_answer = chat.ask("What is the predicted time to failure?", context)
    assert "110 seconds" in ttf_answer
    assert "0.92" in ttf_answer

    # 3. Ask about remediation plan
    rem_answer = chat.ask("What is the recommended remediation action?", context)
    assert "restart_deployment" in rem_answer
    assert "Plan Hash" in rem_answer

    # 4. Ask about diagnostic commands
    cmd_answer = chat.ask("What commands should I run to inspect?", context)
    assert "kubectl" in cmd_answer
    assert "cartservice" in cmd_answer

    # 5. Ask about log errors
    log_answer = chat.ask("What error templates were logged?", context)
    assert "NullPointerException" in log_answer

    # 6. Runbook knowledge fallback
    rb_answer = chat.ask("How to handle high CPU throttling saturation?", context)
    assert "runbook" in rb_answer.lower()
