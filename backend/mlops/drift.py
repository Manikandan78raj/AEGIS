"""Statistical data drift and concept decay detection engine for AEGIS MLOps."""

import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import ks_2samp


class DriftSeverity(StrEnum):
    """Classification of data drift magnitude."""

    NOMINAL = "nominal"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass
class FeatureDriftResult:
    """Detailed drift evaluation for a single numerical feature."""

    feature_name: str
    psi_score: float
    ks_statistic: float
    ks_p_value: float
    drift_detected: bool
    severity: DriftSeverity
    message: str

    def to_dict(self) -> dict[str, Any]:
        """Convert to serializable dictionary."""
        return {
            "feature_name": self.feature_name,
            "psi_score": round(self.psi_score, 4),
            "ks_statistic": round(self.ks_statistic, 4),
            "ks_p_value": round(self.ks_p_value, 6),
            "drift_detected": self.drift_detected,
            "severity": self.severity.value,
            "message": self.message,
        }


@dataclass
class DatasetDriftReport:
    """Comprehensive dataset-level drift report across multiple features."""

    timestamp: float
    total_features: int
    drifted_features_count: int
    drift_share: float
    dataset_drift_detected: bool
    feature_results: dict[str, FeatureDriftResult] = field(default_factory=dict)
    critical_features_drifted: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Convert report to serializable dictionary."""
        return {
            "timestamp": self.timestamp,
            "total_features": self.total_features,
            "drifted_features_count": self.drifted_features_count,
            "drift_share": round(self.drift_share, 4),
            "dataset_drift_detected": self.dataset_drift_detected,
            "critical_features_drifted": self.critical_features_drifted,
            "feature_results": {k: v.to_dict() for k, v in self.feature_results.items()},
        }


def calculate_psi(
    reference: np.ndarray | list[float],
    current: np.ndarray | list[float],
    num_bins: int = 10,
    epsilon: float = 1e-4,
) -> float:
    """Calculate the Population Stability Index (PSI) between reference and current samples.

    PSI = sum((Actual_i - Expected_i) * ln(Actual_i / Expected_i))

    Args:
        reference: Baseline reference distribution array.
        current: Live current distribution array.
        num_bins: Number of quantiles for binning.
        epsilon: Small smoothing epsilon to prevent division by zero.

    Returns:
        float: Non-negative PSI score.
    """
    ref_arr = np.asarray(reference, dtype=float).ravel()
    cur_arr = np.asarray(current, dtype=float).ravel()

    # Filter out NaNs
    ref_arr = ref_arr[~np.isnan(ref_arr)]
    cur_arr = cur_arr[~np.isnan(cur_arr)]

    if len(ref_arr) == 0 or len(cur_arr) == 0:
        return 0.0

    # If both reference and current are constant
    ref_std = np.std(ref_arr)
    cur_std = np.std(cur_arr)
    if ref_std < 1e-6 and cur_std < 1e-6:
        # Same constant value -> zero drift
        if np.isclose(np.mean(ref_arr), np.mean(cur_arr), atol=1e-4):
            return 0.0
        return 1.0  # Step shift in constant signal

    # Quantile bin edges based on reference distribution
    percentiles = np.linspace(0, 100, num_bins + 1)
    bin_edges = np.percentile(ref_arr, percentiles)

    # Ensure unique monotonic bin edges
    bin_edges = np.unique(bin_edges)
    if len(bin_edges) < 2:
        bin_edges = np.array([ref_arr.min() - 1e-3, ref_arr.max() + 1e-3])

    # Extend outer boundaries to cover all current data
    bin_edges[0] = min(bin_edges[0], cur_arr.min() - 1e-3)
    bin_edges[-1] = max(bin_edges[-1], cur_arr.max() + 1e-3)

    # Compute frequency counts in each bin
    ref_counts, _ = np.histogram(ref_arr, bins=bin_edges)
    cur_counts, _ = np.histogram(cur_arr, bins=bin_edges)

    # Convert to probability distributions with smoothing
    ref_prob = ref_counts / len(ref_arr)
    cur_prob = cur_counts / len(cur_arr)

    ref_prob = np.where(ref_prob == 0, epsilon, ref_prob)
    cur_prob = np.where(cur_prob == 0, epsilon, cur_prob)

    # Normalize back to sum to 1
    ref_prob /= np.sum(ref_prob)
    cur_prob /= np.sum(cur_prob)

    # PSI calculation
    psi_value = np.sum((cur_prob - ref_prob) * np.log(cur_prob / ref_prob))
    return float(max(0.0, psi_value))


def calculate_ks_2sample(
    reference: np.ndarray | list[float],
    current: np.ndarray | list[float],
) -> tuple[float, float]:
    """Compute two-sample Kolmogorov-Smirnov test.

    Returns:
        tuple[float, float]: (ks_statistic, p_value)
    """
    ref_arr = np.asarray(reference, dtype=float).ravel()
    cur_arr = np.asarray(current, dtype=float).ravel()

    ref_arr = ref_arr[~np.isnan(ref_arr)]
    cur_arr = cur_arr[~np.isnan(cur_arr)]

    if len(ref_arr) == 0 or len(cur_arr) == 0:
        return 0.0, 1.0

    res = ks_2samp(ref_arr, cur_arr)
    return float(res.statistic), float(res.pvalue)


DEFAULT_CRITICAL_FEATURES = [
    "memory_slope_mib_per_min",
    "cpu_throttling_ratio",
    "error_rate",
    "memory_percent",
    "cpu_usage_cores",
]


class DataDriftDetector:
    """Monitors telemetry feature streams for distributional drift against baseline references."""

    def __init__(
        self,
        reference_data: pd.DataFrame | dict[str, np.ndarray],
        critical_features: list[str] | None = None,
        psi_warning_threshold: float = 0.10,
        psi_critical_threshold: float = 0.25,
        ks_alpha: float = 0.05,
        dataset_drift_ratio_threshold: float = 0.30,
    ) -> None:
        """Initialize detector with reference baseline distributions."""
        if isinstance(reference_data, pd.DataFrame):
            self.reference_data: dict[str, np.ndarray] = {
                col: reference_data[col].to_numpy(dtype=float)
                for col in reference_data.columns
                if pd.api.types.is_numeric_dtype(reference_data[col])
            }
        else:
            self.reference_data = {k: np.asarray(v, dtype=float) for k, v in reference_data.items()}

        self.critical_features = critical_features or DEFAULT_CRITICAL_FEATURES
        self.psi_warning_threshold = psi_warning_threshold
        self.psi_critical_threshold = psi_critical_threshold
        self.ks_alpha = ks_alpha
        self.dataset_drift_ratio_threshold = dataset_drift_ratio_threshold

    def analyze_feature(
        self,
        feature_name: str,
        current_data: np.ndarray | list[float],
    ) -> FeatureDriftResult:
        """Analyze a single numerical feature for statistical drift."""
        ref = self.reference_data.get(feature_name)
        if ref is None:
            return FeatureDriftResult(
                feature_name=feature_name,
                psi_score=0.0,
                ks_statistic=0.0,
                ks_p_value=1.0,
                drift_detected=False,
                severity=DriftSeverity.NOMINAL,
                message=f"Feature '{feature_name}' not present in reference baseline.",
            )

        psi = calculate_psi(ref, current_data)
        ks_stat, p_val = calculate_ks_2sample(ref, current_data)

        # Classify drift severity
        drift_detected = False
        if psi >= self.psi_critical_threshold:
            severity = DriftSeverity.CRITICAL
            drift_detected = True
            msg = (
                f"Critical drift: PSI={psi:.4f} >= {self.psi_critical_threshold} (KS p={p_val:.4f})"
            )
        elif psi >= self.psi_warning_threshold and p_val < self.ks_alpha:
            severity = DriftSeverity.WARNING
            drift_detected = True
            msg = f"Moderate drift: PSI={psi:.4f} >= {self.psi_warning_threshold} and KS p={p_val:.4f} < {self.ks_alpha}"
        elif p_val < 0.01 and psi >= 0.05:
            severity = DriftSeverity.WARNING
            drift_detected = True
            msg = f"Statistical distribution divergence: KS p={p_val:.4f} < 0.01 (PSI={psi:.4f})"
        else:
            severity = DriftSeverity.NOMINAL
            msg = f"Nominal: PSI={psi:.4f}, KS p={p_val:.4f}"

        return FeatureDriftResult(
            feature_name=feature_name,
            psi_score=psi,
            ks_statistic=ks_stat,
            ks_p_value=p_val,
            drift_detected=drift_detected,
            severity=severity,
            message=msg,
        )

    def analyze_dataset(
        self,
        current_df: pd.DataFrame,
    ) -> DatasetDriftReport:
        """Analyze all numerical features present in current_df against baseline."""
        results: dict[str, FeatureDriftResult] = {}
        drifted_count = 0
        critical_drifted: list[str] = []

        target_features = [
            col
            for col in current_df.columns
            if col in self.reference_data and pd.api.types.is_numeric_dtype(current_df[col])
        ]

        for feat in target_features:
            res = self.analyze_feature(feat, current_df[feat].to_numpy(dtype=float))
            results[feat] = res

            if res.drift_detected:
                drifted_count += 1
                if feat in self.critical_features and res.severity == DriftSeverity.CRITICAL:
                    critical_drifted.append(feat)

        total = len(target_features)
        drift_share = (drifted_count / total) if total > 0 else 0.0

        # Dataset drift triggers if ratio threshold is exceeded OR any critical feature shows critical PSI
        dataset_drift = (
            drift_share >= self.dataset_drift_ratio_threshold or len(critical_drifted) > 0
        )

        return DatasetDriftReport(
            timestamp=time.time(),
            total_features=total,
            drifted_features_count=drifted_count,
            drift_share=drift_share,
            dataset_drift_detected=dataset_drift,
            feature_results=results,
            critical_features_drifted=critical_drifted,
        )


class PerformanceDecayDetector:
    """Monitors rolling inference accuracy and false positive rates to flag concept decay."""

    def __init__(
        self,
        baseline_mae: float = 0.08,
        mae_degradation_ratio: float = 0.20,
        baseline_fpr: float = 0.02,
        fpr_threshold: float = 0.05,
    ) -> None:
        """Initialize detector with baseline performance expectations."""
        self.baseline_mae = baseline_mae
        self.mae_degradation_ratio = mae_degradation_ratio
        self.baseline_fpr = baseline_fpr
        self.fpr_threshold = fpr_threshold

    def evaluate(
        self,
        current_mae: float,
        current_fpr: float,
    ) -> dict[str, Any]:
        """Check whether current model performance has decayed past tolerance thresholds."""
        mae_threshold = self.baseline_mae * (1.0 + self.mae_degradation_ratio)
        mae_decay = current_mae > mae_threshold
        fpr_decay = current_fpr > self.fpr_threshold

        retraining_recommended = mae_decay or fpr_decay

        reasons = []
        if mae_decay:
            reasons.append(
                f"MAE degraded to {current_mae:.4f} (baseline: {self.baseline_mae:.4f}, limit: {mae_threshold:.4f})"
            )
        if fpr_decay:
            reasons.append(
                f"FPR spiked to {current_fpr:.4f} (baseline: {self.baseline_fpr:.4f}, limit: {self.fpr_threshold:.4f})"
            )

        return {
            "decay_detected": retraining_recommended,
            "retraining_recommended": retraining_recommended,
            "current_mae": current_mae,
            "baseline_mae": self.baseline_mae,
            "current_fpr": current_fpr,
            "baseline_fpr": self.baseline_fpr,
            "reasons": reasons,
        }
