"""Model Registry and Safe Promotion Gate for AEGIS ML Forecasters (ADR-005 / ADR-006)."""

import json
import time
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any


class ModelStage(StrEnum):
    """Lifecycle stage of a registered ML model."""

    DEVELOPMENT = "development"
    CHALLENGER = "challenger"
    CHAMPION = "champion"
    ARCHIVED = "archived"


@dataclass
class ModelMetadata:
    """Metadata describing a registered model artifact and validation metrics."""

    model_name: str
    version: str
    stage: ModelStage
    created_at: float
    metrics: dict[str, float]
    parameters: dict[str, Any] = field(default_factory=dict)
    artifact_path: str = ""
    description: str = ""
    promoted_at: float | None = None
    promoted_by: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Convert metadata to dictionary."""
        d = asdict(self)
        d["stage"] = self.stage.value
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ModelMetadata":
        """Reconstruct metadata from dictionary."""
        stage_val = data.get("stage", "development")
        return cls(
            model_name=data["model_name"],
            version=data["version"],
            stage=ModelStage(stage_val),
            created_at=data["created_at"],
            metrics=data.get("metrics", {}),
            parameters=data.get("parameters", {}),
            artifact_path=data.get("artifact_path", ""),
            description=data.get("description", ""),
            promoted_at=data.get("promoted_at"),
            promoted_by=data.get("promoted_by", ""),
        )


@dataclass
class PromotionGatePolicy:
    """Defensive rules governing whether a candidate model may displace the champion."""

    max_allowed_mae: float = 0.15
    max_allowed_fpr: float = 0.05
    min_mae_improvement_pct: float = 0.0  # e.g., 0.05 for 5% improvement required

    def evaluate_candidate(
        self,
        candidate: ModelMetadata,
        champion: ModelMetadata | None = None,
    ) -> tuple[bool, str]:
        """Evaluate candidate metrics against promotion criteria and current champion.

        Returns:
            tuple[bool, str]: (passed_gate, explanation)
        """
        cand_mae = candidate.metrics.get("mae")
        cand_fpr = candidate.metrics.get("fpr", 0.0)

        if cand_mae is None:
            return False, "Gate rejected: candidate is missing required 'mae' metric."

        # Rule 1: Absolute error limits
        if cand_mae > self.max_allowed_mae:
            return (
                False,
                f"Gate rejected: candidate MAE ({cand_mae:.4f}) exceeds threshold ({self.max_allowed_mae:.4f}).",
            )

        if cand_fpr > self.max_allowed_fpr:
            return (
                False,
                f"Gate rejected: candidate false positive rate ({cand_fpr:.4f}) exceeds max allowed ({self.max_allowed_fpr:.4f}).",
            )

        # Rule 2: Comparative check against existing champion
        if champion is not None:
            champ_mae = champion.metrics.get("mae")
            if champ_mae is not None:
                required_mae = champ_mae * (1.0 - self.min_mae_improvement_pct)
                if cand_mae > required_mae:
                    return (
                        False,
                        f"Gate rejected: candidate MAE ({cand_mae:.4f}) does not beat champion MAE ({champ_mae:.4f}) by {self.min_mae_improvement_pct * 100:.1f}%.",
                    )

        return True, "Gate passed: candidate satisfies all performance criteria."


class ModelRegistry:
    """Manages versioned model artifacts and handles champion promotion transitions."""

    def __init__(
        self,
        storage_path: Path | str | None = None,
        policy: PromotionGatePolicy | None = None,
    ) -> None:
        """Initialize registry backed by JSON file or in-memory storage."""
        self.storage_path = Path(storage_path) if storage_path else None
        self.policy = policy or PromotionGatePolicy()
        self._models: dict[str, dict[str, ModelMetadata]] = {}  # {name: {version: ModelMetadata}}

        if self.storage_path and self.storage_path.exists():
            self._load()

    def _save(self) -> None:
        """Persist registry state to disk if storage path configured."""
        if not self.storage_path:
            return

        self.storage_path.parent.mkdir(parents=True, exist_ok=True)
        dumpable = {
            name: {ver: meta.to_dict() for ver, meta in versions.items()}
            for name, versions in self._models.items()
        }
        with open(self.storage_path, "w", encoding="utf-8") as f:
            json.dump(dumpable, f, indent=2)

    def _load(self) -> None:
        """Load registry state from disk."""
        if not self.storage_path or not self.storage_path.exists():
            return

        try:
            with open(self.storage_path, encoding="utf-8") as f:
                raw = json.load(f)
            self._models = {
                name: {
                    ver: ModelMetadata.from_dict(meta_dict) for ver, meta_dict in versions.items()
                }
                for name, versions in raw.items()
            }
        except Exception:
            self._models = {}

    def register_model(
        self,
        model_name: str,
        version: str,
        metrics: dict[str, float],
        stage: ModelStage = ModelStage.DEVELOPMENT,
        parameters: dict[str, Any] | None = None,
        artifact_path: str = "",
        description: str = "",
    ) -> ModelMetadata:
        """Register a new model version."""
        if model_name not in self._models:
            self._models[model_name] = {}

        meta = ModelMetadata(
            model_name=model_name,
            version=version,
            stage=stage,
            created_at=time.time(),
            metrics=metrics,
            parameters=parameters or {},
            artifact_path=artifact_path,
            description=description,
        )
        self._models[model_name][version] = meta
        self._save()
        return meta

    def get_model(self, model_name: str, version: str) -> ModelMetadata | None:
        """Retrieve a specific model version."""
        return self._models.get(model_name, {}).get(version)

    def get_champion(self, model_name: str) -> ModelMetadata | None:
        """Retrieve the currently designated champion for a model name."""
        versions = self._models.get(model_name, {})
        for meta in versions.values():
            if meta.stage == ModelStage.CHAMPION:
                return meta
        return None

    def list_models(self, model_name: str | None = None) -> list[ModelMetadata]:
        """List registered models, optionally filtered by model name."""
        if model_name:
            return list(self._models.get(model_name, {}).values())

        out = []
        for versions in self._models.values():
            out.extend(versions.values())
        return out

    def promote_to_champion(
        self,
        model_name: str,
        version: str,
        promoter: str = "automated-gate",
        force: bool = False,
    ) -> tuple[bool, str]:
        """Evaluate candidate against promotion gate and promote to champion if passed."""
        candidate = self.get_model(model_name, version)
        if not candidate:
            return False, f"Model '{model_name}' version '{version}' not found in registry."

        champion = self.get_champion(model_name)

        if not force:
            passed, reason = self.policy.evaluate_candidate(candidate, champion)
            if not passed:
                candidate.stage = ModelStage.CHALLENGER
                self._save()
                return False, reason
        else:
            reason = "Forced promotion override."

        # Demote existing champion to ARCHIVED
        if champion and champion.version != version:
            champion.stage = ModelStage.ARCHIVED

        # Promote candidate
        candidate.stage = ModelStage.CHAMPION
        candidate.promoted_at = time.time()
        candidate.promoted_by = promoter
        self._save()

        return (
            True,
            f"Model '{model_name}' version '{version}' successfully promoted to CHAMPION. ({reason})",
        )
