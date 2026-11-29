import React from "react";
import { ShieldCheck, Activity, AlertTriangle, Radio } from "lucide-react";

interface HeaderProps {
  clusterContext: string;
  activeIncidentsCount: number;
  isReplayMode: boolean;
  onToggleMode: () => void;
}

export const Header: React.FC<HeaderProps> = ({
  clusterContext,
  activeIncidentsCount,
  isReplayMode,
  onToggleMode,
}) => {
  return (
    <header className="flex items-center justify-between px-6 py-4 bg-[#111827] border-b border-gray-800">
      <div className="flex items-center space-x-3">
        <div className="p-2 bg-blue-600/20 text-blue-400 rounded-lg border border-blue-500/30">
          <ShieldCheck className="w-6 h-6" />
        </div>
        <div>
          <div className="flex items-center space-x-2">
            <h1 className="text-xl font-bold tracking-tight text-white">AEGIS</h1>
            <span className="text-xs px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-400 border border-blue-500/20 font-mono">
              v0.1.0
            </span>
          </div>
          <p className="text-xs text-gray-400">Autonomous SRE Engine for Kubernetes</p>
        </div>
      </div>

      <div className="flex items-center space-x-4">
        {/* Cluster Status Pill */}
        <div className="flex items-center space-x-2 px-3 py-1.5 rounded-full bg-gray-800/80 border border-gray-700 text-xs text-gray-300">
          <div className="w-2 h-2 rounded-full bg-emerald-400 animate-pulse" />
          <span className="font-mono">{clusterContext}</span>
        </div>

        {/* Incidents Indicator */}
        <div
          className={`flex items-center space-x-2 px-3 py-1.5 rounded-full text-xs font-semibold border ${
            activeIncidentsCount > 0
              ? "bg-red-500/10 border-red-500/30 text-red-400"
              : "bg-emerald-500/10 border-emerald-500/30 text-emerald-400"
          }`}
        >
          {activeIncidentsCount > 0 ? (
            <AlertTriangle className="w-4 h-4 text-red-400" />
          ) : (
            <Activity className="w-4 h-4 text-emerald-400" />
          )}
          <span>{activeIncidentsCount} Active Incident{activeIncidentsCount === 1 ? "" : "s"}</span>
        </div>

        {/* Live vs Replay Toggle */}
        <button
          onClick={onToggleMode}
          className={`flex items-center space-x-2 px-4 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
            isReplayMode
              ? "bg-amber-600/20 border-amber-500/40 text-amber-300 hover:bg-amber-600/30"
              : "bg-blue-600/20 border-blue-500/40 text-blue-300 hover:bg-blue-600/30"
          }`}
        >
          <Radio className={`w-3.5 h-3.5 ${isReplayMode ? "text-amber-400 animate-spin" : "text-blue-400"}`} />
          <span>Mode: {isReplayMode ? "Scenario Replay" : "Live Cluster"}</span>
        </button>
      </div>
    </header>
  );
};
