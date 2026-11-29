"""Unit tests for AEGIS FastAPI REST & Replay API endpoints."""

from fastapi.testclient import TestClient

from backend.api.main import app
from backend.rca.topology import BOUTIQUE_SERVICES

client = TestClient(app)


def test_api_health_endpoint():
    """Verify system health endpoint returns 200 with cluster metadata."""
    response = client.get("/api/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["version"] == "0.1.0"
    assert "kind-aegis-local" in data["cluster_context"]


def test_api_topology_endpoint():
    """Verify topology endpoint exposes all 11 Online Boutique services and valid edges."""
    response = client.get("/api/topology")
    assert response.status_code == 200
    data = response.json()
    assert "nodes" in data
    assert "edges" in data

    node_ids = {n["id"] for n in data["nodes"]}
    for svc in BOUTIQUE_SERVICES:
        assert svc in node_ids

    assert len(data["edges"]) >= 10
    first_edge = data["edges"][0]
    assert "source" in first_edge
    assert "target" in first_edge


def test_api_replay_runs_and_execution():
    """Verify listing runs and stepping scenario replay."""
    runs_resp = client.get("/api/replay/runs")
    assert runs_resp.status_code == 200
    runs = runs_resp.json()
    assert isinstance(runs, list)

    if len(runs) > 0:
        first_run = runs[0]
        run_id = first_run["run_id"]

        start_resp = client.post(f"/api/replay/{run_id}/start?speed_multiplier=1.0")
        assert start_resp.status_code == 200
        start_data = start_resp.json()
        assert start_data["run_id"] == run_id
        assert start_data["total_steps"] > 0

        step_resp = client.get(f"/api/replay/{run_id}/step")
        assert step_resp.status_code == 200
        step_data = step_resp.json()
        assert "timestamp" in step_data
        assert "metrics" in step_data
        assert "rca_result" in step_data


def test_api_incidents_and_remediation_lifecycle():
    """Verify incident retrieval, plan hash validation, approval, and execution."""
    inc_resp = client.get("/api/incidents/inc-synthetic-demo")
    assert inc_resp.status_code == 200
    inc_data = inc_resp.json()
    assert "plan" in inc_data
    plan_data = inc_data["plan"]
    plan_id = plan_data["plan_id"]
    plan_hash = plan_data["plan_hash"]

    # 1. Reject invalid plan hash
    bad_approve_resp = client.post(
        f"/api/remediation/{plan_id}/approve",
        json={"plan_hash": "invalid_hash_value_12345", "approver": "sre-test"},
    )
    assert bad_approve_resp.status_code == 400

    # 2. Accept valid plan hash
    good_approve_resp = client.post(
        f"/api/remediation/{plan_id}/approve",
        json={"plan_hash": plan_hash, "approver": "sre-lead"},
    )
    assert good_approve_resp.status_code == 200
    assert good_approve_resp.json()["status"] == "APPROVED"

    # 3. Execute approved plan under safe guards
    exec_resp = client.post(f"/api/remediation/{plan_id}/execute")
    assert exec_resp.status_code == 200
    exec_data = exec_resp.json()
    assert exec_data["success"] is True
    assert exec_data["plan_id"] == plan_id


def test_api_copilot_chat():
    """Verify interactive SRE Copilot chat endpoint grounded in runbooks."""
    resp = client.post(
        "/api/copilot/chat",
        json={
            "question": "What is the recommended remediation for a memory leak?",
            "incident_id": "inc-test-chat",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "answer" in data
    assert len(data["answer"]) > 10
    assert data["incident_id"] == "inc-test-chat"
