"""Log feature extraction and template mining using Drain3 for AEGIS.

Mines structural templates from semi-structured log lines, identifies
novel log signatures, and quantifies error ratios across sliding windows.
"""

import re
from typing import Any

from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

from features.schemas import ServiceLogEvent


def create_default_template_miner() -> TemplateMiner:
    """Create a configured Drain3 TemplateMiner with standard masking rules."""
    config = TemplateMinerConfig()
    config.drain_sim_th = 0.5
    config.drain_depth = 4
    config.drain_max_children = 100
    config.drain_max_clusters = 1024

    # Masking instructions
    config.masking_instructions = [
        MaskingInstruction(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", "IP"),
        MaskingInstruction(
            r"\b[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}\b",
            "UUID",
        ),
        MaskingInstruction(r"\b0x[0-9a-fA-F]+\b", "HEX"),
        MaskingInstruction(r"\b\d+\b", "NUM"),
    ]

    return TemplateMiner(config=config)


class LogFeatureExtractor:
    """Extracts template mining and error rate features from log events."""

    # Patterns indicating errors across Python, Go, Java, and Node services
    _ERROR_SEVERITIES = {"ERROR", "FATAL", "CRITICAL", "ERR"}
    _ERROR_REGEX = re.compile(
        r"(?:error|exception|fatal|panic|failed|failure|traceback|crash|critical|oom|killed|terminated|timeout)",
        re.IGNORECASE,
    )

    def __init__(self, miner: TemplateMiner | None = None) -> None:
        """Initialize log feature extractor with an optional custom miner."""
        self.miner = miner or create_default_template_miner()
        self._known_cluster_ids: set[int] = set()

    def reset(self) -> None:
        """Reset learned template states (useful when starting a clean experiment run)."""
        self.miner = create_default_template_miner()
        self._known_cluster_ids.clear()

    def is_error_event(self, event: ServiceLogEvent) -> bool:
        """Check whether a log event represents an error condition."""
        if event.severity.upper() in self._ERROR_SEVERITIES:
            return True
        return bool(self._ERROR_REGEX.search(event.message))

    def extract_log_features(
        self,
        events: list[ServiceLogEvent],
    ) -> dict[str, Any]:
        """Process a window of log events and extract structured features.

        Args:
            events: List of log events within the time window.

        Returns:
            Dictionary containing log feature metrics:
            - log_line_count: Total lines in window
            - log_error_count: Number of error lines
            - log_error_ratio: Error lines / total lines (0.0 if empty)
            - unique_template_count: Number of distinct templates in window
            - new_template_count: Templates never seen prior to this window
            - template_ids: List of cluster IDs observed in this window
        """
        if not events:
            return {
                "log_line_count": 0,
                "log_error_count": 0,
                "log_error_ratio": 0.0,
                "unique_template_count": 0,
                "new_template_count": 0,
                "template_ids": [],
            }

        log_line_count = len(events)
        log_error_count = 0
        window_cluster_ids: list[int] = []
        newly_observed_clusters: set[int] = set()

        for ev in events:
            if self.is_error_event(ev):
                log_error_count += 1

            result = self.miner.add_log_message(ev.message)
            cluster_id = result["cluster_id"]
            window_cluster_ids.append(cluster_id)

            if cluster_id not in self._known_cluster_ids:
                newly_observed_clusters.add(cluster_id)

        # Update persistent known clusters
        self._known_cluster_ids.update(newly_observed_clusters)

        log_error_ratio = log_error_count / log_line_count if log_line_count > 0 else 0.0
        unique_clusters = set(window_cluster_ids)

        return {
            "log_line_count": log_line_count,
            "log_error_count": log_error_count,
            "log_error_ratio": float(log_error_ratio),
            "unique_template_count": len(unique_clusters),
            "new_template_count": len(newly_observed_clusters),
            "template_ids": window_cluster_ids,
        }
