"""Evaluation harness for Root Cause Analysis implementing RCAEval benchmark metrics."""

from dataclasses import dataclass
from typing import Any

import numpy as np


@dataclass
class RCAEvalReport:
    """Benchmark performance report across incident scenarios."""

    num_incidents: int
    top1_accuracy: float  # Hit@1
    top3_accuracy: float  # Hit@3
    top5_accuracy: float  # Hit@5
    mean_reciprocal_rank: float  # MRR
    avg_duration_ms: float

    def to_dict(self) -> dict[str, Any]:
        """Convert report to dictionary."""
        return {
            "num_incidents": self.num_incidents,
            "top1_accuracy": self.top1_accuracy,
            "top3_accuracy": self.top3_accuracy,
            "top5_accuracy": self.top5_accuracy,
            "mean_reciprocal_rank": self.mean_reciprocal_rank,
            "avg_duration_ms": self.avg_duration_ms,
        }


class RCAEvaluator:
    """Evaluates RCA accuracy metrics following standard RCAEval methodology."""

    def evaluate(
        self,
        ground_truth: list[str],
        ranked_predictions: list[list[str]],
        durations_ms: list[float] | None = None,
    ) -> RCAEvalReport:
        """Evaluate ranked RCA predictions against ground-truth injected root causes.

        Args:
            ground_truth: List of true faulty service names for each incident.
            ranked_predictions: List of candidate service rankings (ordered top to bottom).
            durations_ms: Optional execution times in milliseconds.

        Returns:
            RCAEvalReport.
        """
        n = len(ground_truth)
        if n == 0 or len(ranked_predictions) != n:
            return RCAEvalReport(
                num_incidents=0,
                top1_accuracy=0.0,
                top3_accuracy=0.0,
                top5_accuracy=0.0,
                mean_reciprocal_rank=0.0,
                avg_duration_ms=0.0,
            )

        top1_hits = 0
        top3_hits = 0
        top5_hits = 0
        reciprocal_ranks = []

        for target, ranks in zip(ground_truth, ranked_predictions, strict=False):
            if not ranks:
                reciprocal_ranks.append(0.0)
                continue

            # Top-1 Hit
            if ranks[0] == target:
                top1_hits += 1

            # Top-3 Hit
            if target in ranks[:3]:
                top3_hits += 1

            # Top-5 Hit
            if target in ranks[:5]:
                top5_hits += 1

            # Reciprocal rank (1 / rank)
            if target in ranks:
                rank_idx = ranks.index(target) + 1
                reciprocal_ranks.append(1.0 / rank_idx)
            else:
                reciprocal_ranks.append(0.0)

        avg_duration = float(np.mean(durations_ms)) if durations_ms else 0.0

        return RCAEvalReport(
            num_incidents=n,
            top1_accuracy=float(top1_hits / n),
            top3_accuracy=float(top3_hits / n),
            top5_accuracy=float(top5_hits / n),
            mean_reciprocal_rank=float(np.mean(reciprocal_ranks)),
            avg_duration_ms=avg_duration,
        )
