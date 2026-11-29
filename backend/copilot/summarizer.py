"""Incident brief synthesis and LLM diagnosis copilot for SRE operators."""

from dataclasses import dataclass, field
from typing import Any

from backend.copilot.rag import RunbookChunk
from backend.rca.engine import RCAResult
from backend.remediation.plan import RemediationPlan
from training.forecaster.base import ForecasterPrediction
from training.log_anomaly.base import LogAnomalyPrediction


@dataclass
class IncidentContext:
    """Full operational incident state used to ground LLM copilot reasoning."""

    incident_id: str
    timestamp: float
    target_service: str
    forecaster_alert: ForecasterPrediction | None = None
    log_anomaly: LogAnomalyPrediction | None = None
    rca_result: RCAResult | None = None
    remediation_plan: RemediationPlan | None = None
    relevant_runbooks: list[tuple[RunbookChunk, float]] = field(default_factory=list)


@dataclass
class IncidentBrief:
    """Synthesized executive incident brief with strict runbook citations."""

    incident_id: str
    title: str
    severity: str  # CRITICAL, HIGH, MEDIUM, LOW
    summary: str
    root_cause_analysis: str
    runbook_guidance: list[dict[str, Any]]
    remediation_summary: dict[str, Any]
    diagnostic_commands: list[str]

    def to_dict(self) -> dict[str, Any]:
        """Convert brief to dictionary."""
        return {
            "incident_id": self.incident_id,
            "title": self.title,
            "severity": self.severity,
            "summary": self.summary,
            "root_cause_analysis": self.root_cause_analysis,
            "runbook_guidance": self.runbook_guidance,
            "remediation_summary": self.remediation_summary,
            "diagnostic_commands": self.diagnostic_commands,
        }


class IncidentSummarizer:
    """Generates structured incident briefs and diagnostic guidance grounded in telemetry and RAG."""

    def generate_brief(self, context: IncidentContext) -> IncidentBrief:
        """Synthesize multi-modal incident context into an executive report with source citations."""
        svc = context.target_service

        # 1. Determine Severity
        severity = "MEDIUM"
        ttf = None
        if (
            context.forecaster_alert
            and context.forecaster_alert.predicted_time_to_failure_seconds is not None
        ):
            ttf = context.forecaster_alert.predicted_time_to_failure_seconds
            if ttf <= 120.0:
                severity = "CRITICAL"
            elif ttf <= 300.0:
                severity = "HIGH"

        if (
            severity == "MEDIUM"
            and context.log_anomaly
            and context.log_anomaly.anomaly_score >= 0.70
        ):
            severity = "HIGH"

        # 2. Formulate Title
        alert_reason = (
            context.forecaster_alert.alert_reason
            if context.forecaster_alert
            else "Telemetry Anomaly"
        )
        title = f"[{severity}] Service Degradation Incident on '{svc}' ({alert_reason})"

        # 3. Formulate Summary
        ttf_str = f"{ttf:.0f}s" if ttf is not None else "unknown horizon"
        summary_lines = [
            f"At timestamp {context.timestamp:.0f}, AEGIS detected an active infrastructure anomaly affecting microservice '{svc}'.",
            f"Failure Forecaster flagged risk_score={context.forecaster_alert.risk_score:.2f} with predicted Time-to-Failure (TTF) of {ttf_str}."
            if context.forecaster_alert
            else f"Automated monitoring identified elevated service stress on '{svc}'.",
        ]
        if context.log_anomaly and context.log_anomaly.is_anomaly:
            summary_lines.append(
                f"Log Anomaly Detector identified anomalous log activity (score={context.log_anomaly.anomaly_score:.2f}). "
                f"Novel templates: {', '.join(context.log_anomaly.novel_templates) if context.log_anomaly.novel_templates else 'None'}."
            )

        summary = " ".join(summary_lines)

        # 4. Root Cause Analysis Synthesis
        rca_lines = []
        if context.rca_result:
            top_cause = context.rca_result.top_root_cause
            confidence = context.rca_result.confidence
            rca_lines.append(
                f"Personalized PageRank localized the primary root cause to '{top_cause}' with {confidence:.1%} localization confidence."
            )
            if context.rca_result.symptom_services:
                symptoms_str = ", ".join(context.rca_result.symptom_services)
                rca_lines.append(f"Upstream callers exhibiting cascading symptoms: {symptoms_str}.")
            if top_cause in context.rca_result.evidence:
                evidence_items = "; ".join(context.rca_result.evidence[top_cause])
                rca_lines.append(f"Diagnostic telemetry evidence: {evidence_items}.")
        else:
            rca_lines.append(f"Direct anomaly telemetry isolated on service '{svc}'.")

        rca_text = " ".join(rca_lines)

        # 5. Runbook Guidance and Source Attribution
        runbook_items = []
        diag_commands = []
        for chunk, score in context.relevant_runbooks:
            runbook_items.append(
                {
                    "source_file": f"{chunk.runbook_name}.md",
                    "section": chunk.section_title,
                    "citation": f"[{chunk.chunk_id}]",
                    "relevance_score": round(score, 3),
                    "procedure": chunk.content,
                }
            )
            for cmd in chunk.diagnostic_commands:
                formatted_cmd = cmd.replace("<service>", svc)
                if formatted_cmd not in diag_commands:
                    diag_commands.append(formatted_cmd)

        if not diag_commands:
            diag_commands = [
                f"kubectl top pods -n boutique -l app={svc}",
                f"kubectl describe pod -n boutique -l app={svc}",
                f"kubectl logs -n boutique -l app={svc} --tail=100",
            ]

        # 6. Remediation Action Summary
        remediation_dict = {}
        if context.remediation_plan:
            plan = context.remediation_plan
            remediation_dict = {
                "plan_id": plan.plan_id,
                "action_type": plan.action.action_type.value,
                "target_service": plan.action.service,
                "reason": plan.action.reason,
                "expected_impact": plan.action.expected_impact,
                "plan_hash": plan.plan_hash,
                "status": plan.status,
                "dry_run_diff": plan.dry_run_diff,
            }

        return IncidentBrief(
            incident_id=context.incident_id,
            title=title,
            severity=severity,
            summary=summary,
            root_cause_analysis=rca_text,
            runbook_guidance=runbook_items,
            remediation_summary=remediation_dict,
            diagnostic_commands=diag_commands[:5],
        )
