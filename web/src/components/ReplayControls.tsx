import React from "react";
import { Play, Pause, SkipForward, RotateCcw } from "lucide-react";
import { ReplayRun } from "../types";

interface ReplayControlsProps {
  runs: ReplayRun[];
  selectedRunId: string;
  onSelectRun: (runId: string) => void;
  isPlaying: boolean;
  onTogglePlay: () => void;
  onStep: () => void;
  onReset: () => void;
  currentStep: number;
  totalSteps: number;
  speed: number;
  onChangeSpeed: (speed: number) => void;
}

export const ReplayControls: React.FC<ReplayControlsProps> = ({
  runs,
  selectedRunId,
  onSelectRun,
  isPlaying,
  onTogglePlay,
  onStep,
  onReset,
  currentStep,
  totalSteps,
  speed,
  onChangeSpeed,
}) => {
  const progressPercent = totalSteps > 0 ? (currentStep / totalSteps) * 100 : 0;

  return (
    <div className="bg-[#111827] rounded-xl border border-gray-800 p-4 flex flex-col md:flex-row items-center justify-between gap-4">
      {/* Run Selection Dropdown */}
      <div className="flex items-center space-x-3 w-full md:w-auto">
        <label className="text-xs font-semibold text-gray-400 whitespace-nowrap">Scenario Run:</label>
        <select
          value={selectedRunId}
          onChange={(e) => onSelectRun(e.target.value)}
          className="bg-gray-900 border border-gray-700 rounded-lg px-3 py-1.5 text-xs text-gray-200 focus:outline-none focus:border-blue-500 w-full md:w-64"
        >
          {runs.map((r) => (
            <option key={r.run_id} value={r.run_id}>
              {r.fault_type} ({r.target_service}) - {r.run_id.slice(-8)}
            </option>
          ))}
          {runs.length === 0 && <option value="">No recorded runs found</option>}
        </select>
      </div>

      {/* Playback Buttons & Timeline */}
      <div className="flex-1 flex items-center space-x-4 max-w-xl w-full">
        <div className="flex items-center space-x-2">
          <button
            onClick={onTogglePlay}
            disabled={!selectedRunId}
            className="p-2 rounded-lg bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-40 transition-colors"
            title={isPlaying ? "Pause" : "Play Replay"}
          >
            {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
          </button>
          <button
            onClick={onStep}
            disabled={!selectedRunId || isPlaying}
            className="p-2 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 disabled:opacity-40 transition-colors"
            title="Step Next Window"
          >
            <SkipForward className="w-4 h-4" />
          </button>
          <button
            onClick={onReset}
            disabled={!selectedRunId}
            className="p-2 rounded-lg bg-gray-800 hover:bg-gray-700 text-gray-300 disabled:opacity-40 transition-colors"
            title="Reset to Beginning"
          >
            <RotateCcw className="w-4 h-4" />
          </button>
        </div>

        {/* Progress track */}
        <div className="flex-1 space-y-1">
          <div className="flex justify-between text-[11px] text-gray-400 font-mono">
            <span>Window {currentStep} / {totalSteps}</span>
            <span>{progressPercent.toFixed(0)}%</span>
          </div>
          <div className="w-full h-2 bg-gray-800 rounded-full overflow-hidden">
            <div
              className="h-full bg-blue-500 transition-all duration-200"
              style={{ width: `${progressPercent}%` }}
            />
          </div>
        </div>
      </div>

      {/* Speed multiplier toggles */}
      <div className="flex items-center space-x-1 bg-gray-900 border border-gray-800 p-1 rounded-lg">
        {[1, 5, 10].map((s) => (
          <button
            key={s}
            onClick={() => onChangeSpeed(s)}
            className={`px-2.5 py-1 text-xs font-mono rounded ${
              speed === s ? "bg-blue-600 text-white font-bold" : "text-gray-400 hover:text-gray-200"
            }`}
          >
            {s}x
          </button>
        ))}
      </div>
    </div>
  );
};
