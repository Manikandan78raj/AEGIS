"""Hybrid Log Anomaly Detector combining Drain3, Isolation Forest, and Novel Template Detection.

Enforces Rule 5 (Baseline Ladder), Rule 6 (Split by Run), and Rule 7 (Zero Train/Serve Skew).
"""

from pathlib import Path
from typing import Any

import joblib
import numpy as np

from features.logs import create_default_template_miner
from features.schemas import ServiceLogEvent
from training.log_anomaly.base import BaseLogAnomalyDetector, LogAnomalyPrediction
from training.log_anomaly.count_vector import (
    IsolationForestLogDetector,
    PCALogDetector,
    TemplateCountVectorizer,
)
from training.log_anomaly.novel_template import NovelTemplateDetector


class HybridLogAnomalyDetector(BaseLogAnomalyDetector):
    """End-to-end Log Anomaly Detector for AEGIS."""

    def __init__(
        self,
        anomaly_threshold: float = 0.55,
        n_estimators: int = 100,
        model_name: str = "hybrid_log_anomaly_detector",
    ) -> None:
        """Initialize hybrid log anomaly detector.

        Args:
            anomaly_threshold: Alerting threshold in [0.0, 1.0].
            n_estimators: Trees in the Isolation Forest baseline.
            model_name: Name identifier for the detector instance.
        """
        super().__init__(
            model_name=model_name,
            model_tier="hybrid_drain_iforest",
            anomaly_threshold=anomaly_threshold,
        )
        self.miner = create_default_template_miner()
        self.vectorizer = TemplateCountVectorizer(normalize="ratio")
        self.iso_forest = IsolationForestLogDetector(n_estimators=n_estimators, random_state=42)
        self.pca = PCALogDetector(random_state=42)
        self.novel_detector = NovelTemplateDetector()
        self.is_trained = False

    def fit_windows(
        self,
        normal_windows: list[dict[str, Any]],
    ) -> None:
        """Train baseline distributions and register known templates on normal run windows.

        Args:
            normal_windows: List of window dicts, each containing:
              - 'service': str
              - 'events': list[ServiceLogEvent] or list of message strings
        """
        if not normal_windows:
            return

        window_template_ids: list[list[int]] = []

        for win in normal_windows:
            svc = win.get("service", "unknown")
            events = win.get("events", [])
            t_ids = []
            t_strings = []

            for ev in events:
                msg = ev.message if isinstance(ev, ServiceLogEvent) else str(ev)
                res = self.miner.add_log_message(msg)
                cluster_id = int(res["cluster_id"])
                template_str = str(res.get("template_mined", msg))
                t_ids.append(cluster_id)
                t_strings.append(template_str)

            window_template_ids.append(t_ids)
            self.novel_detector.register_normal_templates(svc, t_strings)

        # Fit vectorizer and anomaly models
        X = self.vectorizer.fit_transform(window_template_ids)
        if len(X) > 0 and X.shape[1] > 0:
            self.iso_forest.fit(X)
            self.pca.fit(X)

        self.is_trained = True

    def score_events(
        self,
        service: str,
        timestamp: float,
        events: list[ServiceLogEvent],
    ) -> LogAnomalyPrediction:
        """Score a window of log events for an individual service."""
        if not events:
            return LogAnomalyPrediction(
                service=service,
                timestamp=timestamp,
                anomaly_score=0.0,
                is_anomaly=False,
                novel_templates=[],
                top_contributing_templates=[],
                explanation="No log events in window",
                model_name=self.model_name,
                model_tier=self.model_tier,
            )

        miner_results = []
        cluster_ids = []
        cluster_counts: dict[int, int] = {}
        cluster_to_template: dict[int, str] = {}

        for ev in events:
            res = self.miner.add_log_message(ev.message)
            miner_results.append(res)
            cid = int(res["cluster_id"])
            cluster_ids.append(cid)
            cluster_counts[cid] = cluster_counts.get(cid, 0) + 1
            cluster_to_template[cid] = str(res.get("template_mined", ev.message))

        # 1. Novel template scoring
        novel_score, novel_templates, novel_reasons = self.novel_detector.evaluate_window_templates(
            service, events, miner_results
        )

        # 2. Statistical distribution scoring (Isolation Forest + PCA)
        dist_score = 0.0
        dist_reasons = []
        if self.is_trained and self.vectorizer.is_fitted:
            vec = self.vectorizer.transform([cluster_ids])
            iso_score = self.iso_forest.score_vector(vec)
            pca_score = self.pca.score_vector(vec)
            dist_score = 0.70 * iso_score + 0.30 * pca_score

            if iso_score >= self.anomaly_threshold:
                dist_reasons.append(f"frequency_distribution_outlier(iso_score={iso_score:.2f})")

        # 3. Blended composite anomaly score
        if novel_score >= 0.70:
            # Novel error templates take immediate priority
            final_score = max(novel_score, dist_score)
        else:
            final_score = 0.75 * dist_score + 0.25 * novel_score

        final_score = float(np.clip(final_score, 0.0, 1.0))
        is_anomaly = final_score >= self.anomaly_threshold

        # Top contributing templates by count in this window
        sorted_clusters = sorted(cluster_counts.items(), key=lambda kv: kv[1], reverse=True)
        top_templates = [
            f"[{count}x] {cluster_to_template[cid]}" for cid, count in sorted_clusters[:3]
        ]

        all_reasons = novel_reasons + dist_reasons
        if not all_reasons:
            explanation = "normal" if not is_anomaly else f"anomaly_score={final_score:.2f}"
        else:
            explanation = " | ".join(all_reasons)

        return LogAnomalyPrediction(
            service=service,
            timestamp=timestamp,
            anomaly_score=final_score,
            is_anomaly=is_anomaly,
            novel_templates=novel_templates,
            top_contributing_templates=top_templates,
            explanation=explanation,
            model_name=self.model_name,
            model_tier=self.model_tier,
        )

    def save(self, path: Path | str) -> None:
        """Persist detector state, vectorizer vocabulary, and trained models to disk."""
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        state = {
            "model_name": self.model_name,
            "model_tier": self.model_tier,
            "anomaly_threshold": self.anomaly_threshold,
            "is_trained": self.is_trained,
            "vectorizer": self.vectorizer,
            "iso_forest": self.iso_forest,
            "pca": self.pca,
            "novel_detector": self.novel_detector,
        }
        joblib.dump(state, str(p))

    def load(self, path: Path | str) -> None:
        """Load detector state from disk."""
        p = Path(path)
        state = joblib.load(str(p))
        self.model_name = state["model_name"]
        self.model_tier = state["model_tier"]
        self.anomaly_threshold = float(state["anomaly_threshold"])
        self.is_trained = bool(state["is_trained"])
        self.vectorizer = state["vectorizer"]
        self.iso_forest = state["iso_forest"]
        self.pca = state["pca"]
        self.novel_detector = state["novel_detector"]
