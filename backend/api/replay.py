"""Scenario Replay Engine for historical chaos experiment replay and demonstration (ADR-004)."""

import json
from pathlib import Path
from typing import Any

import pandas as pd

from backend.rca.engine import RootCauseAnalysisEngine
from backend.remediation.recommender import RemediationRecommender
from features.schemas import ServiceFeatureVector
from training.forecaster.base import ForecasterPrediction
from training.forecaster.tier1_linear import LinearExtrapolationForecaster


class ScenarioReplayEngine:
    """Loads and steps through historical chaos run telemetry to demonstrate early warning."""

    def __init__(self, runs_dir: Path | str = "data/runs") -> None:
        """Initialize replay engine."""
        self.runs_dir = Path(runs_dir)
        self.forecaster = LinearExtrapolationForecaster()
        self.rca_engine = RootCauseAnalysisEngine()
        self.recommender = RemediationRecommender()
        self._active_sessions: dict[str, dict[str, Any]] = {}

    def list_available_runs(self) -> list[dict[str, Any]]:
        """List all completed runs with available telemetry and metadata."""
        if not self.runs_dir.exists():
            return []

        runs = []
        for run_path in sorted(self.runs_dir.iterdir(), reverse=True):
            if not run_path.is_dir():
                continue

            meta_file = run_path / "metadata.json"
            feat_file = run_path / "features.parquet"

            if not meta_file.exists() or not feat_file.exists():
                continue

            try:
                with open(meta_file, encoding="utf-8") as f:
                    meta = json.load(f)
                runs.append(
                    {
                        "run_id": run_path.name,
                        "fault_type": meta.get("fault_metadata", {}).get("fault_type", "unknown"),
                        "target_service": meta.get("fault_metadata", {}).get(
                            "target_service", "none"
                        ),
                        "duration_seconds": float(meta.get("duration_seconds", 300.0)),
                        "start_time": meta.get("start_time", ""),
                    }
                )
            except Exception:
                continue

        return runs

    def start_replay(self, run_id: str, speed_multiplier: float = 1.0) -> dict[str, Any]:
        """Initialize a replay session for a specific run."""
        run_path = self.runs_dir / run_id
        feat_file = run_path / "features.parquet"
        meta_file = run_path / "metadata.json"

        if not feat_file.exists() or not meta_file.exists():
            raise FileNotFoundError(f"Run {run_id} does not contain valid features and metadata")

        df = pd.read_parquet(feat_file)
        with open(meta_file, encoding="utf-8") as f:
            meta = json.load(f)

        timestamps = sorted(df["timestamp"].unique().tolist())

        session = {
            "run_id": run_id,
            "meta": meta,
            "df": df,
            "timestamps": timestamps,
            "current_index": 0,
            "speed_multiplier": speed_multiplier,
        }
        self._active_sessions[run_id] = session

        return {
            "run_id": run_id,
            "total_steps": len(timestamps),
            "start_timestamp": timestamps[0] if timestamps else 0.0,
            "end_timestamp": timestamps[-1] if timestamps else 0.0,
            "speed_multiplier": speed_multiplier,
        }

    def step_replay(self, run_id: str) -> dict[str, Any]:
        """Advance replay by one time window and evaluate AEGIS models live."""
        session = self._active_sessions.get(run_id)
        if not session:
            # Auto-start if not started
            self.start_replay(run_id)
            session = self._active_sessions[run_id]

        idx = session["current_index"]
        timestamps = session["timestamps"]

        if idx >= len(timestamps):
            return {
                "run_id": run_id,
                "is_complete": True,
                "current_index": idx,
                "total_steps": len(timestamps),
            }

        ts = timestamps[idx]
        df_step = session["df"][session["df"]["timestamp"] == ts]

        feature_vectors: list[ServiceFeatureVector] = []
        forecaster_predictions: list[ForecasterPrediction] = []

        for _, row in df_step.iterrows():
            fv = ServiceFeatureVector(
                timestamp=float(row["timestamp"]),
                service=str(row["service"]),
                window_duration_seconds=float(row.get("window_duration_seconds", 300.0)),
                memory_working_set_bytes=float(row["memory_working_set_bytes"]),
                memory_limit_bytes=float(row["memory_limit_bytes"]),
                memory_percent=float(row["memory_percent"]),
                memory_slope_bytes_per_sec=float(row["memory_slope_bytes_per_sec"]),
                memory_slope_mib_per_min=float(row["memory_slope_mib_per_min"]),
                cpu_usage_cores=float(row["cpu_usage_cores"]),
                cpu_throttling_ratio=float(row["cpu_throttling_ratio"]),
                restart_count=int(row["restart_count"]),
                request_rate=float(row["request_rate"]),
                error_rate=float(row["error_rate"]),
                p95_latency_ms=float(row["p95_latency_ms"]),
                seconds_since_last_deploy=float(row["seconds_since_last_deploy"]),
                log_line_count=int(row.get("log_line_count", 0)),
                log_error_count=int(row.get("log_error_count", 0)),
                log_error_ratio=float(row.get("log_error_ratio", 0.0)),
                unique_template_count=int(row.get("unique_template_count", 0)),
                new_template_count=int(row.get("new_template_count", 0)),
            )
            feature_vectors.append(fv)
            pred = self.forecaster.predict_vector(fv)
            forecaster_predictions.append(pred)

        # Run RCA
        rca_res = self.rca_engine.analyze_incident_window(
            timestamp=ts,
            feature_vectors=feature_vectors,
            forecaster_predictions=forecaster_predictions,
        )

        # Recommend Action
        root_cause_fv = next(
            (fv for fv in feature_vectors if fv.service == rca_res.top_root_cause), None
        )
        root_cause_pred = next(
            (p for p in forecaster_predictions if p.service == rca_res.top_root_cause), None
        )

        action = self.recommender.recommend_action(
            rca_result=rca_res,
            root_cause_features=root_cause_fv,
            forecaster_prediction=root_cause_pred,
        )

        session["current_index"] += 1

        metrics = {
            fv.service: {
                "service": fv.service,
                "memory_usage_bytes": fv.memory_working_set_bytes,
                "memory_limit_bytes": fv.memory_limit_bytes,
                "memory_percent": fv.memory_percent,
                "memory_risk": pred.risk_score,
                "error_rate": fv.error_rate,
                "cpu_usage_cores": fv.cpu_usage_cores,
            }
            for fv, pred in zip(feature_vectors, forecaster_predictions, strict=False)
        }

        return {
            "run_id": run_id,
            "current_index": idx,
            "total_steps": len(timestamps),
            "timestamp": ts,
            "is_complete": session["current_index"] >= len(timestamps),
            "metrics": metrics,
            "feature_vectors": [fv.__dict__ for fv in feature_vectors],
            "forecaster_predictions": [p.to_dict() for p in forecaster_predictions],
            "rca_result": rca_res.to_dict(),
            "recommended_action": action.to_dict(),
        }
