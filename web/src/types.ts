export interface TopologyNode {
  id: string;
  label: string;
  status: "healthy" | "warning" | "critical";
  risk_score: number;
  memory_percent: number;
  error_rate: number;
}

export interface TopologyEdge {
  source: string;
  target: string;
  weight: number;
  is_active: boolean;
  is_degraded: boolean;
}

export interface ReplayRun {
  run_id: string;
  fault_type: string;
  target_service: string;
  duration_seconds: number;
  start_time: string;
}

export interface RemediationPlan {
  plan_id: string;
  timestamp: number;
  expires_at: number;
  action: {
    action_type: string;
    service: string;
    parameters: Record<string, any>;
    reason: string;
    expected_impact: string;
  };
  dry_run_diff: string;
  plan_hash: string;
  status: string;
  approved_by?: string;
}

export interface Incident {
  incident_id: string;
  target_service: string;
  timestamp: number;
  rca_result?: {
    top_root_cause: string;
    confidence: number;
    ranked_candidates: [string, number][];
    symptom_services: string[];
    evidence: Record<string, string[]>;
  };
  plan?: RemediationPlan;
  brief?: {
    title: string;
    severity: string;
    summary: string;
    root_cause_analysis: string;
    diagnostic_commands: string[];
  };
}
