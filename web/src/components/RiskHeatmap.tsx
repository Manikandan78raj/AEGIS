import React from "react";
import { TopologyNode } from "../types";
import { AlertCircle, CheckCircle2, TrendingUp } from "lucide-react";

interface RiskHeatmapProps {
  nodes: TopologyNode[];
  selectedService: string | null;
  onSelectService: (service: string) => void;
}

export const RiskHeatmap: React.FC<RiskHeatmapProps> = ({
  nodes,
  selectedService,
  onSelectService,
}) => {
  return (
    <div className="bg-[#111827] rounded-xl border border-gray-800 p-5">
      <div className="flex items-center justify-between mb-4">
        <div>
          <h2 className="text-sm font-semibold text-gray-200">Microservice Fleet Risk Heatmap</h2>
          <p className="text-xs text-gray-400">Real-time risk scores & resource pressure across 11 services</p>
        </div>
        <div className="flex items-center space-x-3 text-xs text-gray-400">
          <div className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded bg-emerald-500/20 border border-emerald-500/40" />
            <span>&lt;0.50 (Nominal)</span>
          </div>
          <div className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded bg-amber-500/20 border border-amber-500/40" />
            <span>0.50-0.75 (Warning)</span>
          </div>
          <div className="flex items-center space-x-1">
            <span className="w-2.5 h-2.5 rounded bg-red-500/20 border border-red-500/40" />
            <span>&gt;0.75 (Critical)</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-3">
        {nodes.map((node) => {
          const isSelected = selectedService === node.id;
          const isCritical = node.risk_score >= 0.75 || node.memory_percent >= 85.0 || node.error_rate >= 0.05;
          const isWarning = !isCritical && node.risk_score >= 0.50;

          let badgeColor = "bg-emerald-500/10 border-emerald-500/30 text-emerald-400";
          let borderColor = "border-gray-800 hover:border-gray-700 bg-gray-900/60";

          if (isCritical) {
            badgeColor = "bg-red-500/20 border-red-500/40 text-red-400";
            borderColor = "border-red-500/50 bg-red-950/20";
          } else if (isWarning) {
            badgeColor = "bg-amber-500/20 border-amber-500/40 text-amber-400";
            borderColor = "border-amber-500/50 bg-amber-950/20";
          }

          if (isSelected) {
            borderColor += " ring-2 ring-blue-500";
          }

          return (
            <button
              key={node.id}
              onClick={() => onSelectService(node.id)}
              className={`p-3.5 rounded-lg border text-left transition-all ${borderColor}`}
            >
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-semibold text-gray-200 truncate pr-1">{node.label}</span>
                <span className={`text-[10px] px-1.5 py-0.5 rounded font-mono font-bold border ${badgeColor}`}>
                  {(node.risk_score * 100).toFixed(0)}%
                </span>
              </div>

              <div className="space-y-1.5 text-[11px] text-gray-400">
                <div className="flex items-center justify-between">
                  <span>Memory:</span>
                  <span className={`font-mono ${node.memory_percent >= 85.0 ? "text-red-400 font-bold" : "text-gray-300"}`}>
                    {node.memory_percent.toFixed(1)}%
                  </span>
                </div>
                <div className="flex items-center justify-between">
                  <span>Error Rate:</span>
                  <span className={`font-mono ${node.error_rate >= 0.05 ? "text-red-400 font-bold" : "text-gray-300"}`}>
                    {(node.error_rate * 100).toFixed(1)}%
                  </span>
                </div>
              </div>

              {/* Status bar */}
              <div className="mt-2.5 h-1.5 w-full bg-gray-800 rounded-full overflow-hidden">
                <div
                  className={`h-full transition-all duration-300 ${
                    isCritical ? "bg-red-500" : isWarning ? "bg-amber-500" : "bg-emerald-500"
                  }`}
                  style={{ width: `${Math.max(5, Math.min(100, node.risk_score * 100))}%` }}
                />
              </div>
            </button>
          );
        })}
      </div>
    </div>
  );
};
