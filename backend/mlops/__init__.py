"""AEGIS MLOps package: Drift Detection, Model Registry & Automated Retraining."""

from backend.mlops.drift import (
    DataDriftDetector,
    DatasetDriftReport,
    DriftSeverity,
    FeatureDriftResult,
    PerformanceDecayDetector,
    calculate_ks_2sample,
    calculate_psi,
)
from backend.mlops.registry import (
    ModelMetadata,
    ModelRegistry,
    ModelStage,
    PromotionGatePolicy,
)
from backend.mlops.retraining import (
    AutomatedRetrainingPipeline,
    RetrainingResult,
    RetrainingTrigger,
)

__all__ = [
    "AutomatedRetrainingPipeline",
    "DataDriftDetector",
    "DatasetDriftReport",
    "DriftSeverity",
    "FeatureDriftResult",
    "ModelMetadata",
    "ModelRegistry",
    "ModelStage",
    "PerformanceDecayDetector",
    "PromotionGatePolicy",
    "RetrainingResult",
    "RetrainingTrigger",
    "calculate_ks_2sample",
    "calculate_psi",
]
