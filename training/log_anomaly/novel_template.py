"""Novel log template detector and semantic error signature scanner."""

import re
from typing import Any

from features.schemas import ServiceLogEvent


class NovelTemplateDetector:
    """Detects previously unseen log templates and assesses semantic error severity."""

    _ERROR_REGEX = re.compile(
        r"(?:error|exception|fatal|panic|failed|failure|traceback|crash|critical|oom|killed|terminated|timeout)",
        re.IGNORECASE,
    )

    def __init__(self) -> None:
        """Initialize registry of known normal templates."""
        # service -> set of known template strings
        self.known_templates: dict[str, set[str]] = {}

    def register_normal_templates(self, service: str, templates: list[str]) -> None:
        """Register known benign templates for a service observed during baseline runs."""
        if service not in self.known_templates:
            self.known_templates[service] = set()
        self.known_templates[service].update(templates)

    def is_error_template(self, template_str: str) -> bool:
        """Check if a template string semantically matches an error condition."""
        return bool(self._ERROR_REGEX.search(template_str))

    def evaluate_window_templates(
        self,
        service: str,
        events: list[ServiceLogEvent],
        template_miner_results: list[dict[str, Any]],
    ) -> tuple[float, list[str], list[str]]:
        """Evaluate templates in a time window against the known normal baseline.

        Args:
            service: Target service name.
            events: List of ServiceLogEvent objects in the window.
            template_miner_results: List of Drain3 miner result dicts ('template_mined', etc.).

        Returns:
            Tuple of:
              - novel_anomaly_score: float in [0.0, 1.0]
              - novel_template_list: list of unique unseen template strings
              - explanation_tokens: list of reason strings
        """
        known = self.known_templates.get(service, set())
        unseen_templates: set[str] = set()
        unseen_error_templates: set[str] = set()

        for ev, res in zip(events, template_miner_results, strict=False):
            t_str = str(res.get("template_mined", ev.message))
            if t_str not in known:
                unseen_templates.add(t_str)
                if self.is_error_template(t_str) or ev.severity.upper() in {
                    "ERROR",
                    "FATAL",
                    "CRITICAL",
                }:
                    unseen_error_templates.add(t_str)

        if not unseen_templates:
            return 0.0, [], []

        reasons = []
        # Calculate novel anomaly score:
        # Novel error templates represent severe risk (base 0.70 + 0.10 per distinct error template)
        if unseen_error_templates:
            novel_score = min(1.0, 0.70 + 0.10 * len(unseen_error_templates))
            reasons.append(
                f"{len(unseen_error_templates)} novel error template(s) observed: "
                + ", ".join(list(unseen_error_templates)[:3])
            )
        else:
            # Unseen templates without explicit error keywords represent mild drift (e.g. new deploy)
            novel_score = min(0.35, 0.10 + 0.05 * len(unseen_templates))
            reasons.append(f"{len(unseen_templates)} new benign log template(s)")

        return float(novel_score), sorted(unseen_templates), reasons
