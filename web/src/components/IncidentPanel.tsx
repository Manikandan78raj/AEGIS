import React, { useState } from "react";
import { CheckCircle2, ShieldAlert, Cpu, HardDrive, Terminal } from "lucide-react";
import { Incident } from "../types";

interface IncidentPanelProps {
  incident: Incident | null;
  onApprovePlan: (planId: string, planHash: string) => Promise<void>;
  onExecutePlan: (planId: string) => Promise<void>;
}

export const IncidentPanel: React.FC<IncidentPanelProps> = ({
  incident,
  onApprovePlan,
  onExecutePlan,
}) => {
  const [isApproving, setIsApproving] = useState(false);
  const [isExecuting, setIsExecuting] = useState(false);

  if (!incident) {
    return (
      <div className="bg-[#111827] rounded-xl border border-gray-800 p-6 flex flex-col items-center justify-center text-center h-full">
        <CheckCircle2 className="w-10 h-10 text-emerald-500 mb-2 opacity-60" />
        <h3 className="text-sm font-semibold text-gray-300">Cluster Status Healthy</h3>
        <p className="text-xs text-gray-500 max-w-xs mt-1">
          No active failure forecasting alerts or unresolved incidents detected across the fleet.
        </p>
      </div>
    );
  }

  const plan = incident.plan;
  const isApproved = plan?.status === "APPROVED";
  const isExecuted = plan?.status === "EXECUTED";

  const handleApprove = async () => {
    if (!plan) return;
    setIsApproving(true);
    try {
      await onApprovePlan(plan.plan_id, plan.plan_hash);
    } finally {
      setIsApproving(false);
    }
  };

  const handleExecute = async () => {
    if (!plan) return;
    setIsExecuting(true);
    try {
      await onExecutePlan(plan.plan_id);
    } finally {
      setIsExecuting(false);
    }
  };

  return (
    <div className="bg-[#111827] rounded-xl border border-gray-800 p-5 space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center space-x-2">
          <div className="p-1.5 rounded bg-red-500/20 text-red-400 border border-red-500/30">
            <ShieldAlert className="w-5 h-5" />
          </div>
          <div>
            <h3 className="text-sm font-bold text-gray-100">{incident.brief?.title || "Active Incident"}</h3>
            <span className="text-[11px] font-mono text-gray-400">{incident.incident_id}</span>
          </div>
        </div>
        <span className="text-xs px-2.5 py-1 rounded bg-red-500/20 text-red-400 border border-red-500/40 font-bold">
          {incident.brief?.severity || "CRITICAL"}
        </span>
      </div>

      {/* Root Cause & Localization */}
      {incident.rca_result && (
        <div className="bg-gray-900/60 rounded-lg p-3 border border-gray-800 space-y-2">
          <div className="flex justify-between items-center text-xs">
            <span className="text-gray-400 font-semibold">Localized Root Cause:</span>
            <span className="font-mono text-red-400 font-bold bg-red-500/10 px-2 py-0.5 rounded border border-red-500/20">
              {incident.rca_result.top_root_cause}
            </span>
          </div>
          <div className="space-y-1">
            <div className="flex justify-between text-[11px] text-gray-400">
              <span>PageRank Confidence Margin:</span>
              <span className="font-mono font-bold text-gray-200">
                {(incident.rca_result.confidence * 100).toFixed(1)}%
              </span>
            </div>
            <div className="w-full h-1.5 bg-gray-800 rounded-full overflow-hidden">
              <div
                className="h-full bg-blue-500"
                style={{ width: `${Math.min(100, incident.rca_result.confidence * 100)}%` }}
              />
            </div>
          </div>
        </div>
      )}

      {/* Summary Narrative */}
      {incident.brief?.summary && (
        <p className="text-xs text-gray-300 leading-relaxed bg-gray-950/40 p-3 rounded-lg border border-gray-900">
          {incident.brief.summary}
        </p>
      )}

      {/* Remediation Plan & Approval */}
      {plan && (
        <div className="bg-gray-900/80 rounded-lg p-3.5 border border-gray-800 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center space-x-1.5 text-xs font-semibold text-gray-200">
              <Terminal className="w-4 h-4 text-blue-400" />
              <span>Proposed Remediation Plan (Defensive Wall 2)</span>
            </div>
            <span
              className={`text-[10px] px-2 py-0.5 rounded font-mono font-bold ${
                isExecuted
                  ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/30"
                  : isApproved
                  ? "bg-blue-500/20 text-blue-400 border border-blue-500/30"
                  : "bg-amber-500/20 text-amber-400 border border-amber-500/30"
              }`}
            >
              {plan.status}
            </span>
          </div>

          <div className="text-[11px] space-y-1 text-gray-400">
            <div><span className="text-gray-500">Action:</span> <code className="text-gray-200 font-bold">{plan.action.action_type}</code> on <code className="text-gray-200">{plan.action.service}</code></div>
            <div><span className="text-gray-500">Reason:</span> {plan.action.reason}</div>
            <div className="truncate"><span className="text-gray-500">SHA-256 Plan Hash:</span> <code className="text-xs text-blue-400">{plan.plan_hash}</code></div>
          </div>

          {/* Dry Run Diff preview */}
          {plan.dry_run_diff && (
            <pre className="p-2.5 rounded bg-gray-950 text-[10px] font-mono text-emerald-400 overflow-x-auto border border-gray-900">
              {plan.dry_run_diff}
            </pre>
          )}

          {/* Action buttons */}
          <div className="flex items-center space-x-2 pt-1">
            {!isApproved && !isExecuted && (
              <button
                onClick={handleApprove}
                disabled={isApproving}
                className="flex-1 py-1.5 px-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-semibold transition-colors disabled:opacity-50"
              >
                {isApproving ? "Verifying Hash..." : "Authorize Plan-Hash Approval"}
              </button>
            )}
            {isApproved && !isExecuted && (
              <button
                onClick={handleExecute}
                disabled={isExecuting}
                className="flex-1 py-1.5 px-3 rounded-lg bg-blue-600 hover:bg-blue-500 text-white text-xs font-semibold transition-colors disabled:opacity-50"
              >
                {isExecuting ? "Executing Safely..." : "Execute Approved Remediation"}
              </button>
            )}
            {isExecuted && (
              <div className="flex-1 text-center py-1.5 rounded-lg bg-emerald-900/30 border border-emerald-500/30 text-emerald-400 text-xs font-semibold">
                Remediation Executed & Verified Healthy
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
