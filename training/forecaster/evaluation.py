"""Evaluation metrics and benchmarking harness for AEGIS Failure Forecasters.

Computes Lead Time, False Alarms per hour, PR-AUC, ROC-AUC, Precision, Recall,
and F1 score strictly on held-out runs (Rule 6).
"""

from dataclasses import dataclass
from typing import Any

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)

from training.forecaster.base import ForecasterPrediction


@dataclass
class ForecasterEvaluationReport:
    """Comprehensive evaluation report for a Failure Forecaster model."""

    model_name: str
    model_tier: str
    total_eval_windows: int
    positive_windows: int
    negative_windows: int
    alert_count: int
    precision: float
    recall: float
    f1: float
    pr_auc: float
    roc_auc: float
    brier_score: float
    mean_lead_time_seconds: float
    false_alarms_per_hour: float

    def to_dict(self) -> dict[str, Any]:
        """Convert evaluation report to dictionary."""
        return {
            "model_name": self.model_name,
            "model_tier": self.model_tier,
            "total_eval_windows": self.total_eval_windows,
            "positive_windows": self.positive_windows,
            "negative_windows": self.negative_windows,
            "alert_count": self.alert_count,
            "precision": round(self.precision, 4),
            "recall": round(self.recall, 4),
            "f1": round(self.f1, 4),
            "pr_auc": round(self.pr_auc, 4),
            "roc_auc": round(self.roc_auc, 4),
            "brier_score": round(self.brier_score, 4),
            "mean_lead_time_seconds": round(self.mean_lead_time_seconds, 1),
            "false_alarms_per_hour": round(self.false_alarms_per_hour, 2),
        }


def evaluate_forecaster_predictions(
    predictions: list[ForecasterPrediction],
    ground_truth_labels: list[int] | np.ndarray,
    actual_failure_timestamps: list[float | None] | None = None,
    evaluation_duration_hours: float = 1.0,
) -> ForecasterEvaluationReport:
    """Compute benchmark metrics comparing predictions against ground-truth labels.

    Args:
        predictions: List of ForecasterPrediction objects.
        ground_truth_labels: Array of binary ground truth (1 = failure within horizon, 0 = normal).
        actual_failure_timestamps: Optional array of failure event timestamps for lead time calculation.
        evaluation_duration_hours: Total duration of evaluated runs in hours for false alarm rate.

    Returns:
        ForecasterEvaluationReport containing all benchmark metrics.
    """
    if len(predictions) != len(ground_truth_labels):
        raise ValueError(
            f"Length mismatch: {len(predictions)} predictions vs {len(ground_truth_labels)} labels"
        )

    y_true = np.array(ground_truth_labels, dtype=int)
    y_pred = np.array([1 if p.is_alert else 0 for p in predictions], dtype=int)
    y_scores = np.array([p.risk_score for p in predictions], dtype=float)

    total_eval = len(y_true)
    positives = int(np.sum(y_true == 1))
    negatives = int(np.sum(y_true == 0))
    alerts = int(np.sum(y_pred == 1))

    # Basic classification metrics
    precision = float(precision_score(y_true, y_pred, zero_division=0))
    recall = float(recall_score(y_true, y_pred, zero_division=0))
    f1 = float(f1_score(y_true, y_pred, zero_division=0))

    # Area under curves (requires variation in truth labels)
    if positives > 0 and negatives > 0:
        pr_auc = float(average_precision_score(y_true, y_scores))
        try:
            roc_auc = float(roc_auc_score(y_true, y_scores))
        except ValueError:
            roc_auc = 0.5
    elif positives == 0:
        pr_auc = 0.0
        roc_auc = 0.5
    else:
        pr_auc = 1.0
        roc_auc = 1.0

    brier = float(brier_score_loss(y_true, y_scores))

    # False alarm calculation
    # False alarms are alerts on negative windows
    false_positives = int(np.sum((y_pred == 1) & (y_true == 0)))
    hours = max(0.1, evaluation_duration_hours)
    fa_per_hour = false_positives / hours

    # Lead time calculation: time between alert and actual failure
    lead_times = []
    if actual_failure_timestamps is not None:
        for p, y, fail_ts in zip(predictions, y_true, actual_failure_timestamps, strict=False):
            if y == 1 and p.is_alert and fail_ts is not None and fail_ts > p.timestamp:
                lead_times.append(fail_ts - p.timestamp)

    mean_lead_time = float(np.mean(lead_times)) if lead_times else 0.0

    model_name = predictions[0].model_name if predictions else "unknown"
    model_tier = predictions[0].model_tier if predictions else "unknown"

    return ForecasterEvaluationReport(
        model_name=model_name,
        model_tier=model_tier,
        total_eval_windows=total_eval,
        positive_windows=positives,
        negative_windows=negatives,
        alert_count=alerts,
        precision=precision,
        recall=recall,
        f1=f1,
        pr_auc=pr_auc,
        roc_auc=roc_auc,
        brier_score=brier,
        mean_lead_time_seconds=mean_lead_time,
        false_alarms_per_hour=fa_per_hour,
    )
