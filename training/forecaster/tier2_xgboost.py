"""Tier 2 Baseline: Tabular Gradient Boosting Forecaster (XGBoost) for AEGIS.

Enforces Rule 5 (The Baseline Ladder). Trains gradient boosted trees
over 20-dimensional feature vectors to predict failure probability within horizon.
"""

from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from features.schemas import ServiceFeatureVector
from training.forecaster.base import BaseForecaster, ForecasterPrediction

FEATURE_COLUMNS = [
    "memory_working_set_bytes",
    "memory_limit_bytes",
    "memory_percent",
    "memory_slope_bytes_per_sec",
    "memory_slope_mib_per_min",
    "cpu_usage_cores",
    "cpu_throttling_ratio",
    "restart_count",
    "request_rate",
    "error_rate",
    "p95_latency_ms",
    "seconds_since_last_deploy",
    "log_line_count",
    "log_error_count",
    "log_error_ratio",
    "unique_template_count",
    "new_template_count",
]


class XGBoostForecaster(BaseForecaster):
    """Tabular Gradient Boosting Forecaster baseline (Tier 2)."""

    def __init__(
        self,
        horizon_seconds: float = 600.0,
        alert_threshold: float = 0.50,
        n_estimators: int = 100,
        max_depth: int = 4,
        learning_rate: float = 0.05,
        model_file: Path | str | None = None,
    ) -> None:
        """Initialize XGBoost forecaster."""
        super().__init__(
            model_name="xgboost_tabular_baseline",
            model_tier="tier2_xgboost",
            horizon_seconds=horizon_seconds,
            alert_threshold=alert_threshold,
        )
        self.feature_columns = list(FEATURE_COLUMNS)
        self.clf: xgb.XGBClassifier | None = None
        self.is_trained = False

        if model_file and Path(model_file).exists():
            self.load(model_file)
        else:
            self.clf = xgb.XGBClassifier(
                n_estimators=n_estimators,
                max_depth=max_depth,
                learning_rate=learning_rate,
                eval_metric="logloss",
                random_state=42,
            )

    def fit(
        self,
        X: pd.DataFrame | np.ndarray,
        y: pd.Series | np.ndarray,
    ) -> None:
        """Train the XGBoost classifier on tabular feature vectors."""
        if isinstance(X, pd.DataFrame):
            missing_cols = [c for c in self.feature_columns if c not in X.columns]
            if missing_cols:
                raise ValueError(f"Missing required feature columns: {missing_cols}")
            X_data = X[self.feature_columns].values
        else:
            X_data = X

        if self.clf is None:
            self.clf = xgb.XGBClassifier(eval_metric="logloss", random_state=42)

        self.clf.fit(X_data, y)
        self.is_trained = True

    def save(self, path: Path | str) -> None:
        """Save trained model to disk."""
        if not self.clf or not self.is_trained:
            raise RuntimeError("Cannot save untrained XGBoost model")
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        self.clf.save_model(str(p))

    def load(self, path: Path | str) -> None:
        """Load trained model from disk."""
        self.clf = xgb.XGBClassifier()
        self.clf.load_model(str(path))
        self.is_trained = True

    def _extract_feature_array(self, vector: ServiceFeatureVector) -> np.ndarray:
        """Extract ordered numeric feature array from ServiceFeatureVector."""
        return np.array(
            [
                vector.memory_working_set_bytes,
                vector.memory_limit_bytes,
                vector.memory_percent,
                vector.memory_slope_bytes_per_sec,
                vector.memory_slope_mib_per_min,
                vector.cpu_usage_cores,
                vector.cpu_throttling_ratio,
                vector.restart_count,
                vector.request_rate,
                vector.error_rate,
                vector.p95_latency_ms,
                vector.seconds_since_last_deploy,
                vector.log_line_count,
                vector.log_error_count,
                vector.log_error_ratio,
                vector.unique_template_count,
                vector.new_template_count,
            ],
            dtype=np.float32,
        ).reshape(1, -1)

    def predict_vector(self, vector: ServiceFeatureVector) -> ForecasterPrediction:
        """Predict failure probability using the trained XGBoost model."""
        if not self.is_trained or self.clf is None:
            # Fallback to linear extrapolation if model not yet fitted
            raise RuntimeError("XGBoost model must be fitted or loaded before prediction")

        X = self._extract_feature_array(vector)
        prob = float(self.clf.predict_proba(X)[0, 1])

        is_alert = prob >= self.alert_threshold

        # Estimated lead time approximation based on slope if risk is elevated
        predicted_time: float | None = None
        if is_alert:
            if vector.memory_slope_bytes_per_sec > 0 and vector.memory_limit_bytes > 0:
                rem = max(0.0, vector.memory_limit_bytes - vector.memory_working_set_bytes)
                predicted_time = float(round(rem / vector.memory_slope_bytes_per_sec, 1))
            else:
                predicted_time = float(round(self.horizon_seconds * (1.0 - prob), 1))

            alert_reason = (
                f"XGBoost risk score ({prob:.2%}) >= threshold ({self.alert_threshold:.2%})"
            )
        else:
            alert_reason = f"XGBoost risk score normal ({prob:.2%})"

        return ForecasterPrediction(
            service=vector.service,
            timestamp=vector.timestamp,
            risk_score=float(round(prob, 3)),
            is_alert=is_alert,
            predicted_time_to_failure_seconds=predicted_time,
            alert_reason=alert_reason,
            model_name=self.model_name,
            model_tier=self.model_tier,
        )
