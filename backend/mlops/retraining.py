"""Automated Retraining Pipeline triggered by data drift and performance decay (ADR-005 / ADR-007)."""

import time
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error

from backend.mlops.drift import DataDriftDetector, PerformanceDecayDetector
from backend.mlops.registry import ModelRegistry, ModelStage
from training.forecaster.tier2_xgboost import FEATURE_COLUMNS, XGBoostForecaster


class RetrainingTrigger(StrEnum):
    """Reason triggering model retraining."""

    DATA_DRIFT = "data_drift"
    PERFORMANCE_DECAY = "performance_decay"
    SCHEDULED = "scheduled"
    MANUAL = "manual"


@dataclass
class RetrainingResult:
    """Outcome of an automated retraining cycle."""

    success: bool
    trigger: RetrainingTrigger
    model_name: str
    previous_version: str
    new_version: str
    validation_metrics: dict[str, float]
    promoted_to_champion: bool
    promotion_reason: str
    duration_seconds: float
    timestamp: float

    def to_dict(self) -> dict[str, Any]:
        """Convert result to dictionary."""
        return {
            "success": self.success,
            "trigger": self.trigger.value,
            "model_name": self.model_name,
            "previous_version": self.previous_version,
            "new_version": self.new_version,
            "validation_metrics": {k: round(v, 4) for k, v in self.validation_metrics.items()},
            "promoted_to_champion": self.promoted_to_champion,
            "promotion_reason": self.promotion_reason,
            "duration_seconds": round(self.duration_seconds, 3),
            "timestamp": self.timestamp,
        }


class AutomatedRetrainingPipeline:
    """Orchestrates continuous evaluation, automated retraining, and gated model promotion."""

    def __init__(
        self,
        runs_dir: Path | str = "data/runs",
        registry: ModelRegistry | None = None,
        drift_detector: DataDriftDetector | None = None,
        decay_detector: PerformanceDecayDetector | None = None,
        models_dir: Path | str = "data/models",
    ) -> None:
        """Initialize retraining pipeline."""
        self.runs_dir = Path(runs_dir)
        self.models_dir = Path(models_dir)
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.registry = registry or ModelRegistry()
        self.drift_detector = drift_detector
        self.decay_detector = decay_detector or PerformanceDecayDetector()

    def check_triggers(
        self,
        current_telemetry_df: pd.DataFrame | None = None,
        current_mae: float | None = None,
        current_fpr: float | None = None,
    ) -> tuple[bool, RetrainingTrigger | None, str]:
        """Evaluate telemetry and performance monitors for retraining trigger conditions."""
        # 1. Check statistical data drift
        if current_telemetry_df is not None and self.drift_detector is not None:
            drift_report = self.drift_detector.analyze_dataset(current_telemetry_df)
            if drift_report.dataset_drift_detected:
                reasons = drift_report.critical_features_drifted or ["high overall feature drift"]
                return (
                    True,
                    RetrainingTrigger.DATA_DRIFT,
                    f"Data drift detected on {reasons} (drift share: {drift_report.drift_share:.1%})",
                )

        # 2. Check concept / performance decay
        if current_mae is not None or current_fpr is not None:
            decay_res = self.decay_detector.evaluate(
                current_mae=current_mae or 0.05,
                current_fpr=current_fpr or 0.01,
            )
            if decay_res["decay_detected"]:
                return (
                    True,
                    RetrainingTrigger.PERFORMANCE_DECAY,
                    "; ".join(decay_res["reasons"]),
                )

        return False, None, "Nominal operation — no retraining required."

    def load_dataset(self) -> tuple[pd.DataFrame, pd.Series, pd.DataFrame, pd.Series]:
        """Load and split runs into train and validation sets partitioned strictly by run (Rule 7)."""
        run_dfs = []
        if self.runs_dir.exists():
            for p in sorted(self.runs_dir.iterdir()):
                feat_file = p / "features.parquet"
                if feat_file.exists():
                    try:
                        df = pd.read_parquet(feat_file)
                        df["run_id"] = p.name
                        run_dfs.append(df)
                    except Exception:
                        continue

        if not run_dfs:
            # Fallback synthetic training dataset for calibration/testing
            np.random.seed(42)
            n_samples = 300
            data = {col: np.random.uniform(0.0, 100.0, size=n_samples) for col in FEATURE_COLUMNS}
            data["memory_percent"] = np.random.uniform(20.0, 95.0, size=n_samples)
            data["memory_slope_mib_per_min"] = np.random.uniform(-1.0, 20.0, size=n_samples)
            data["error_rate"] = np.random.uniform(0.0, 0.10, size=n_samples)
            data["run_id"] = ["run_synthetic_1"] * 200 + ["run_synthetic_2"] * 100
            combined = pd.DataFrame(data)
            run_dfs = [combined]

        full_df = pd.concat(run_dfs, ignore_index=True)

        # Binary failure label: high memory pressure or high leak rate or spike in errors
        y_label = (
            (full_df["memory_percent"] >= 80.0)
            | (full_df["memory_slope_mib_per_min"] >= 10.0)
            | (full_df["error_rate"] >= 0.03)
        ).astype(int)

        # Split partitioned strictly by run_id
        unique_runs = full_df["run_id"].unique()
        if len(unique_runs) > 1:
            split_idx = max(1, int(len(unique_runs) * 0.7))
            train_runs = set(unique_runs[:split_idx])
            val_runs = set(unique_runs[split_idx:])

            train_mask = full_df["run_id"].isin(train_runs)
            val_mask = full_df["run_id"].isin(val_runs)
        else:
            # Single run partition
            n_train = int(len(full_df) * 0.7)
            train_mask = np.zeros(len(full_df), dtype=bool)
            train_mask[:n_train] = True
            val_mask = ~train_mask

        X_train = full_df.loc[train_mask, FEATURE_COLUMNS]
        y_train = y_label.loc[train_mask]
        X_val = full_df.loc[val_mask, FEATURE_COLUMNS]
        y_val = y_label.loc[val_mask]

        return X_train, y_train, X_val, y_val

    def retrain(
        self,
        model_name: str = "forecaster-xgboost",
        trigger: RetrainingTrigger = RetrainingTrigger.MANUAL,
        force_promote: bool = False,
    ) -> RetrainingResult:
        """Execute automated model retraining and evaluate promotion gate."""
        start_time = time.time()

        # Determine version
        champ = self.registry.get_champion(model_name)
        prev_ver = champ.version if champ else "0.0.0"
        try:
            parts = [int(p) for p in prev_ver.split(".")]
            parts[1] += 1  # increment minor version
            new_ver = ".".join(str(p) for p in parts)
        except Exception:
            new_ver = "1.0.0"

        # 1. Load data
        X_train, y_train, X_val, y_val = self.load_dataset()

        # 2. Train candidate model
        model = XGBoostForecaster(n_estimators=50, max_depth=3)
        model.fit(X_train, y_train)

        # 3. Evaluate on validation set
        y_prob = model.clf.predict_proba(X_val.values)[:, 1] if model.clf else np.zeros(len(y_val))
        val_mae = float(mean_absolute_error(y_val.values, y_prob))

        # False positive rate (predicted >= 0.5 when actual is 0)
        neg_mask = y_val.values == 0
        if np.sum(neg_mask) > 0:
            val_fpr = float(np.sum((y_prob >= 0.5) & neg_mask) / np.sum(neg_mask))
        else:
            val_fpr = 0.0

        metrics = {
            "mae": val_mae,
            "fpr": val_fpr,
            "sample_count": float(len(X_train) + len(X_val)),
        }

        # 4. Save model artifact
        artifact_path = self.models_dir / f"{model_name}-{new_ver}.json"
        model.save(artifact_path)

        # 5. Register in Model Registry
        self.registry.register_model(
            model_name=model_name,
            version=new_ver,
            stage=ModelStage.CHALLENGER,
            metrics=metrics,
            parameters={"trigger": trigger.value, "n_estimators": 50, "max_depth": 3},
            artifact_path=str(artifact_path),
            description=f"Retrained model via trigger '{trigger.value}' on {len(X_train)} samples.",
        )

        # 6. Evaluate Promotion Gate
        promoted, reason = self.registry.promote_to_champion(
            model_name=model_name,
            version=new_ver,
            promoter=f"retraining-pipeline-{trigger.value}",
            force=force_promote,
        )

        duration = time.time() - start_time
        return RetrainingResult(
            success=True,
            trigger=trigger,
            model_name=model_name,
            previous_version=prev_ver,
            new_version=new_ver,
            validation_metrics=metrics,
            promoted_to_champion=promoted,
            promotion_reason=reason,
            duration_seconds=duration,
            timestamp=time.time(),
        )
