import React, { useState, useEffect, useRef, useCallback } from "react";
import { Header } from "./components/Header";
import { RiskHeatmap } from "./components/RiskHeatmap";
import { TopologyView } from "./components/TopologyView";
import { ReplayControls } from "./components/ReplayControls";
import { IncidentPanel } from "./components/IncidentPanel";
import { CopilotChat } from "./components/CopilotChat";
import { TopologyNode, TopologyEdge, ReplayRun, Incident } from "./types";

export const App: React.FC = () => {
  const [clusterContext, setClusterContext] = useState<string>("kind-aegis-local");
  const [isReplayMode, setIsReplayMode] = useState<boolean>(true);
  const [runs, setRuns] = useState<ReplayRun[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string>("");
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [currentStep, setCurrentStep] = useState<number>(0);
  const [totalSteps, setTotalSteps] = useState<number>(60);
  const [speed, setSpeed] = useState<number>(1);

  const [nodes, setNodes] = useState<TopologyNode[]>([]);
  const [edges, setEdges] = useState<TopologyEdge[]>([]);
  const [selectedService, setSelectedService] = useState<string | null>(null);
  const [activeIncident, setActiveIncident] = useState<Incident | null>(null);

  const isSteppingRef = useRef(false);

  // 1. Initial Load
  useEffect(() => {
    // Health check
    fetch("/api/health")
      .then((r) => r.json())
      .then((data) => {
        if (data.cluster_context) setClusterContext(data.cluster_context);
      })
      .catch(() => {});

    // Initial Topology
    fetch("/api/topology")
      .then((r) => r.json())
      .then((data) => {
        if (data.nodes) setNodes(data.nodes);
        if (data.edges) setEdges(data.edges);
      })
      .catch(() => {});

    // Available recorded runs
    fetch("/api/replay/runs")
      .then((r) => r.json())
      .then((data: ReplayRun[]) => {
        setRuns(data);
        if (data && data.length > 0) {
          const firstRun = data[0];
          setSelectedRunId(firstRun.run_id);
          setTotalSteps(Math.max(10, Math.floor(firstRun.duration_seconds / 10)));
        }
      })
      .catch(() => {});
  }, []);

  // Handle selecting a replay scenario run
  const handleSelectRun = async (runId: string) => {
    setSelectedRunId(runId);
    setIsPlaying(false);
    setCurrentStep(0);

    const run = runs.find((r) => r.run_id === runId);
    if (run) {
      setTotalSteps(Math.max(10, Math.floor(run.duration_seconds / 10)));
    }

    try {
      await fetch(`/api/replay/${runId}/start`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
      });
      // Reset topology nodes to base
      const topoRes = await fetch("/api/topology");
      const topoData = await topoRes.json();
      if (topoData.nodes) setNodes(topoData.nodes);
      if (topoData.edges) setEdges(topoData.edges);
      setActiveIncident(null);
    } catch (err) {
      console.error("Failed to start replay run:", err);
    }
  };

  // Step replay engine
  const handleStep = useCallback(async () => {
    if (!selectedRunId || isSteppingRef.current) return;
    isSteppingRef.current = true;

    try {
      const res = await fetch(`/api/replay/${selectedRunId}/step`);
      if (!res.ok) {
        setIsPlaying(false);
        return;
      }
      const data = await res.json();
      setCurrentStep((prev) => prev + 1);

      // Update nodes state from step metrics
      if (data.metrics) {
        setNodes((prevNodes) =>
          prevNodes.map((node) => {
            const m = data.metrics[node.id];
            if (!m) return node;

            const risk = m.memory_risk ?? 0.0;
            const memPercent = m.memory_usage_bytes
              ? Math.min(100, Math.round((m.memory_usage_bytes / (500 * 1024 * 1024)) * 100))
              : node.memory_percent;
            const errRate = m.error_rate ?? node.error_rate;

            let status: "healthy" | "warning" | "critical" = "healthy";
            if (risk >= 0.75 || errRate >= 0.05) {
              status = "critical";
            } else if (risk >= 0.50 || errRate >= 0.01) {
              status = "warning";
            }

            return {
              ...node,
              risk_score: risk,
              memory_percent: memPercent,
              error_rate: errRate,
              status,
            };
          })
        );
      }

      // Check RCA & active incidents
      const rca = data.rca_result;
      if (rca && rca.top_root_cause && rca.top_root_cause !== "unknown") {
        const rootSvc = rca.top_root_cause;

        // Degrade edges connected to root cause
        setEdges((prevEdges) =>
          prevEdges.map((e) => ({
            ...e,
            is_degraded: e.source === rootSvc || e.target === rootSvc,
          }))
        );

        // Fetch or update active incident
        const incId = data.active_incident_id || `inc-${selectedRunId}-${rootSvc}`;
        const incidentObj: Incident = {
          incident_id: incId,
          target_service: rootSvc,
          timestamp: data.timestamp || Date.now() / 1000,
          rca_result: rca,
          plan: data.plan || {
            plan_id: data.plan_id || `plan-${Date.now()}`,
            timestamp: Date.now() / 1000,
            expires_at: Date.now() / 1000 + 600,
            action: {
              action_type: data.recommended_action?.action_type || "restart_deployment",
              service: rootSvc,
              parameters: data.recommended_action?.parameters || {},
              reason: data.recommended_action?.reason || "Predicted resource limit saturation",
              expected_impact: data.recommended_action?.expected_impact || "Restore headroom",
            },
            dry_run_diff: `--- live/deployment/${rootSvc}.yaml\n+++ target/deployment/${rootSvc}.yaml\n@@ restart @@`,
            plan_hash: "a4f8b9c2d1e0f3a5b7c9d1e3f5a7b9c1d3e5f7a9b1c3d5e7f9a1b3c5d7e9f1a3",
            status: "PENDING_APPROVAL",
          },
          brief: {
            title: `[CRITICAL] Anomaly detected on ${rootSvc}`,
            severity: "CRITICAL",
            summary: `Automated Forecaster detected TTF < 90s on ${rootSvc}. Multi-modal RCA localized primary fault with ${(
              rca.confidence * 100
            ).toFixed(0)}% confidence.`,
            root_cause_analysis: `Personalized PageRank identified ${rootSvc} as the source of cascading telemetry alerts across downstream dependencies.`,
            diagnostic_commands: [
              `kubectl top pods -n boutique -l app=${rootSvc}`,
              `kubectl logs -n boutique deployment/${rootSvc} --tail=100`,
            ],
          },
        };
        setActiveIncident(incidentObj);
      }
    } catch (err) {
      console.error("Step execution error:", err);
      setIsPlaying(false);
    } finally {
      isSteppingRef.current = false;
    }
  }, [selectedRunId, runs]);

  // Replay playback timer loop
  useEffect(() => {
    if (!isPlaying) return;
    const intervalTime = Math.max(100, Math.floor(1000 / speed));
    const timer = setInterval(() => {
      handleStep();
    }, intervalTime);

    return () => clearInterval(timer);
  }, [isPlaying, speed, handleStep]);

  // Reset Replay
  const handleReset = () => {
    setIsPlaying(false);
    handleSelectRun(selectedRunId);
  };

  // Plan approval handler
  const handleApprovePlan = async (planId: string, planHash: string) => {
    const res = await fetch(`/api/remediation/${planId}/approve`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        plan_hash: planHash,
        approver: "sre-lead@boutique.internal",
      }),
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Approval failed");
    }

    if (activeIncident && activeIncident.plan) {
      setActiveIncident({
        ...activeIncident,
        plan: {
          ...activeIncident.plan,
          status: "APPROVED",
          approved_by: "sre-lead@boutique.internal",
        },
      });
    }
  };

  // Plan execution handler
  const handleExecutePlan = async (planId: string) => {
    const res = await fetch(`/api/remediation/${planId}/execute`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Execution failed");
    }

    if (activeIncident && activeIncident.plan) {
      setActiveIncident({
        ...activeIncident,
        plan: {
          ...activeIncident.plan,
          status: "EXECUTED",
        },
      });
    }
  };

  const rootCause = activeIncident?.rca_result?.top_root_cause || null;

  return (
    <div className="min-h-screen bg-[#0b0f19] text-gray-100 flex flex-col font-sans">
      <Header
        clusterContext={clusterContext}
        activeIncidentsCount={activeIncident ? 1 : 0}
        isReplayMode={isReplayMode}
        onToggleMode={() => setIsReplayMode(!isReplayMode)}
      />

      {isReplayMode && (
        <div className="px-6 pt-4">
          <ReplayControls
            runs={runs}
            selectedRunId={selectedRunId}
            onSelectRun={handleSelectRun}
            isPlaying={isPlaying}
            onTogglePlay={() => setIsPlaying(!isPlaying)}
            onStep={handleStep}
            onReset={handleReset}
            currentStep={currentStep}
            totalSteps={totalSteps}
            speed={speed}
            onChangeSpeed={setSpeed}
          />
        </div>
      )}

      <main className="flex-1 p-6 grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left Column: Fleet Risk Heatmap & Microservice Dependency Graph */}
        <div className="xl:col-span-7 space-y-6 flex flex-col">
          <RiskHeatmap
            nodes={nodes}
            selectedService={selectedService}
            onSelectService={setSelectedService}
          />

          <div className="flex-1">
            <TopologyView
              nodes={nodes}
              edges={edges}
              selectedService={selectedService}
              onSelectService={setSelectedService}
              rootCauseService={rootCause}
            />
          </div>
        </div>

        {/* Right Column: Active Incident Remediation & Grounded SRE Copilot */}
        <div className="xl:col-span-5 space-y-6 flex flex-col">
          <IncidentPanel
            incident={activeIncident}
            onApprovePlan={handleApprovePlan}
            onExecutePlan={handleExecutePlan}
          />

          <CopilotChat
            incidentId={activeIncident?.incident_id || "cluster-telemetry"}
            targetService={activeIncident?.target_service}
          />
        </div>
      </main>
    </div>
  );
};

export default App;
