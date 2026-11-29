"""Pydantic schemas and API models for the AEGIS Dashboard Backend."""

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """API health status response."""

    status: str = "ok"
    version: str = "0.1.0"
    timestamp: float
    cluster_context: str = "kind-aegis-local"


class TopologyNode(BaseModel):
    """Service node in the dependency graph."""

    id: str
    label: str
    status: str = "healthy"  # healthy, warning, critical
    risk_score: float = 0.0
    memory_percent: float = 0.0
    error_rate: float = 0.0


class TopologyEdge(BaseModel):
    """Call dependency edge between microservices."""

    source: str
    target: str
    weight: float = 1.0
    is_active: bool = True
    is_degraded: bool = False


class TopologyResponse(BaseModel):
    """Complete service dependency topology response."""

    nodes: list[TopologyNode]
    edges: list[TopologyEdge]


class CopilotChatRequest(BaseModel):
    """Chat message request payload."""

    incident_id: str
    question: str


class CopilotChatResponse(BaseModel):
    """Chat message reply payload."""

    answer: str
    incident_id: str
    timestamp: float


class PlanApprovalRequest(BaseModel):
    """Remediation plan approval request."""

    plan_hash: str
    approver: str = "oncall-sre"


class PlanExecutionResponse(BaseModel):
    """Remediation plan execution response."""

    success: bool
    plan_id: str
    message: str
    executed_at: float
    duration_seconds: float


class ReplayRunItem(BaseModel):
    """Summary of a recorded chaos run available for replay."""

    run_id: str
    fault_type: str
    target_service: str
    duration_seconds: float
    start_time: str
