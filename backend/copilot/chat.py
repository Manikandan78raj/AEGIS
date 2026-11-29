"""Interactive SRE Copilot Chat Engine grounded in telemetry and runbooks."""

from backend.copilot.rag import RunbookIndex
from backend.copilot.summarizer import IncidentBrief, IncidentContext


class CopilotChatEngine:
    """Answers operator queries during active incidents, grounded in telemetry and runbooks."""

    def __init__(self, runbook_index: RunbookIndex | None = None) -> None:
        """Initialize copilot chat engine."""
        self.runbook_index = runbook_index or RunbookIndex()

    def ask(
        self,
        question: str,
        context: IncidentContext,
        brief: IncidentBrief | None = None,
    ) -> str:
        """Answer an SRE operator query grounded strictly in incident state and runbooks.

        Args:
            question: Human operator question.
            context: Active incident context.
            brief: Pre-computed incident brief (optional).

        Returns:
            Grounded response string.
        """
        q = question.lower().strip()
        svc = context.target_service

        # 1. Root cause inquiries
        if any(
            w in q for w in ["root cause", "culprit", "who caused", "why failed", "why failing"]
        ):
            if context.rca_result:
                top_cause = context.rca_result.top_root_cause
                conf = context.rca_result.confidence
                ev = context.rca_result.evidence.get(top_cause, ["Telemetry saturation observed"])
                return (
                    f"The primary root cause is **{top_cause}** (identified with {conf:.1%} confidence). "
                    f"Key telemetry evidence: {'; '.join(ev)}. "
                    f"Upstream callers like {', '.join(context.rca_result.symptom_services) or 'none'} "
                    f"are experiencing cascading symptoms rather than originating the failure."
                )
            return f"The incident is centered on service **{svc}** based on isolated anomaly detection."

        # 2. Time-to-Failure inquiries
        if any(
            w in q
            for w in [
                "time to failure",
                "ttf",
                "how long",
                "when fail",
                "failure horizon",
                "predicted",
            ]
        ):
            if (
                context.forecaster_alert
                and context.forecaster_alert.predicted_time_to_failure_seconds is not None
            ):
                ttf = context.forecaster_alert.predicted_time_to_failure_seconds
                risk = context.forecaster_alert.risk_score
                return (
                    f"The Failure Forecaster projects imminent failure in **{ttf:.0f} seconds** (~{ttf / 60:.1f} minutes) "
                    f"with a risk score of {risk:.2f}. Recommended safe action should be authorized promptly."
                )
            return "No definite Time-to-Failure horizon is projected; service is operating under active anomaly alert."

        # 3. Remediation & action inquiries
        if any(
            w in q
            for w in [
                "action",
                "remediation",
                "plan",
                "how to fix",
                "mitigation",
                "restart",
                "rollback",
                "scale",
            ]
        ):
            if context.remediation_plan:
                plan = context.remediation_plan
                return (
                    f"AEGIS recommends **{plan.action.action_type.value}** on `{plan.action.service}`. "
                    f"Reason: {plan.action.reason}. "
                    f"Expected impact: {plan.action.expected_impact}. "
                    f"Plan Hash: `{plan.plan_hash[:16]}...` (status: {plan.status})."
                )
            return f"Recommended standard remediation: check runbook diagnostic steps for service `{svc}`."

        # 4. Diagnostic command inquiries
        if any(
            w in q for w in ["command", "commands", "how to inspect", "diagnose", "kubectl", "logs"]
        ):
            cmds = []
            if brief and brief.diagnostic_commands:
                cmds = brief.diagnostic_commands
            else:
                cmds = [
                    f"kubectl top pods -n boutique -l app={svc}",
                    f"kubectl describe pod -n boutique -l app={svc}",
                    f"kubectl logs -n boutique -l app={svc} --tail=100",
                ]
            formatted_cmds = "\n".join(f"- `{c}`" for c in cmds)
            return f"Diagnostic commands for `{svc}`:\n{formatted_cmds}"

        # 5. Log anomaly & template inquiries
        if any(w in q for w in ["log", "logs", "template", "exception", "error message"]):
            if context.log_anomaly and context.log_anomaly.novel_templates:
                templates = "\n".join(f"- `{t}`" for t in context.log_anomaly.novel_templates)
                return f"Novel error templates mined on `{svc}` (anomaly score {context.log_anomaly.anomaly_score:.2f}):\n{templates}"
            return f"Log activity on `{svc}` shows no novel error templates; anomaly is primarily metric-driven."

        # 6. Fallback: Query runbook RAG index for general queries
        rag_results = self.runbook_index.search(question, top_k=2)
        if rag_results:
            top_chunk, score = rag_results[0]
            return (
                f"According to SRE runbook **{top_chunk.runbook_name}.md** ([{top_chunk.chunk_id}]):\n\n"
                f"{top_chunk.content}"
            )

        return (
            f"Incident query received for `{svc}`. Telemetry shows active incident with status: "
            f"{brief.severity if brief else 'ACTIVE'}."
        )
