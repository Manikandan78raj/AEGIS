"""Unit tests for AEGIS MLOps: Drift Detection, Model Registry & Automated Retraining."""

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend.api.main import app
from backend.mlops.drift import (
    DataDriftDetector,
    DriftSeverity,
    PerformanceDecayDetector,
    calculate_ks_2sample,
    calculate_psi,
)
from backend.mlops.registry import (
    ModelRegistry,
    ModelStage,
    PromotionGatePolicy,
)
from backend.mlops.retraining import (
    AutomatedRetrainingPipeline,
    RetrainingTrigger,
)

client = TestClient(app)


def test_psi_identical_and_shifted_distributions():
    """Verify PSI behaves correctly on identical vs heavily shifted distributions."""
    np.random.seed(42)
    ref = np.random.normal(loc=10.0, scale=2.0, size=500)
    cur_identical = np.random.normal(loc=10.0, scale=2.0, size=500)
    cur_shifted = np.random.normal(loc=16.0, scale=2.0, size=500)

    # Identical distributions should have minimal PSI (< 0.10)
    psi_low = calculate_psi(ref, cur_identical, num_bins=10)
    assert psi_low < 0.10

    # Heavily shifted distribution should have high PSI (>= 0.25)
    psi_high = calculate_psi(ref, cur_shifted, num_bins=10)
    assert psi_high >= 0.25


def test_ks_2sample_test():
    """Verify Kolmogorov-Smirnov test detects distributional differences."""
    np.random.seed(42)
    ref = np.random.normal(loc=0.0, scale=1.0, size=300)
    cur_same = np.random.normal(loc=0.0, scale=1.0, size=300)
    cur_diff = np.random.exponential(scale=2.0, size=300)

    stat_same, p_same = calculate_ks_2sample(ref, cur_same)
    assert p_same > 0.01  # Cannot reject null hypothesis

    stat_diff, p_diff = calculate_ks_2sample(ref, cur_diff)
    assert stat_diff > 0.2
    assert p_diff < 0.001  # Strong evidence of different distributions


def test_data_drift_detector_nominal_and_alert():
    """Verify DataDriftDetector flags dataset drift on critical feature perturbations."""
    np.random.seed(42)
    ref_df = pd.DataFrame(
        {
            "memory_slope_mib_per_min": np.random.normal(1.0, 0.2, 200),
            "cpu_throttling_ratio": np.random.uniform(0.01, 0.05, 200),
            "error_rate": np.random.uniform(0.001, 0.01, 200),
            "memory_percent": np.random.normal(50.0, 5.0, 200),
            "cpu_usage_cores": np.random.normal(0.3, 0.05, 200),
        }
    )

    detector = DataDriftDetector(
        reference_data=ref_df,
        critical_features=["memory_slope_mib_per_min", "error_rate"],
        psi_warning_threshold=0.10,
        psi_critical_threshold=0.25,
    )

    # 1. Nominal current batch
    nominal_df = pd.DataFrame(
        {
            "memory_slope_mib_per_min": np.random.normal(1.02, 0.2, 100),
            "cpu_throttling_ratio": np.random.uniform(0.01, 0.05, 100),
            "error_rate": np.random.uniform(0.001, 0.01, 100),
            "memory_percent": np.random.normal(50.5, 5.0, 100),
            "cpu_usage_cores": np.random.normal(0.31, 0.05, 100),
        }
    )
    rep_nom = detector.analyze_dataset(nominal_df)
    assert rep_nom.dataset_drift_detected is False
    assert len(rep_nom.critical_features_drifted) == 0

    # 2. Injected critical drift on memory_slope
    drifted_df = nominal_df.copy()
    drifted_df["memory_slope_mib_per_min"] = np.random.normal(8.0, 0.2, 100)

    rep_drift = detector.analyze_dataset(drifted_df)
    assert rep_drift.dataset_drift_detected is True
    assert "memory_slope_mib_per_min" in rep_drift.critical_features_drifted
    slope_res = rep_drift.feature_results["memory_slope_mib_per_min"]
    assert slope_res.severity == DriftSeverity.CRITICAL


def test_performance_decay_detector():
    """Verify PerformanceDecayDetector identifies concept degradation."""
    decay_detector = PerformanceDecayDetector(
        baseline_mae=0.05,
        mae_degradation_ratio=0.20,  # Alert at MAE > 0.06
        baseline_fpr=0.02,
        fpr_threshold=0.05,
    )

    # Nominal performance
    nom = decay_detector.evaluate(current_mae=0.048, current_fpr=0.018)
    assert nom["decay_detected"] is False

    # MAE degraded past tolerance
    decay_mae = decay_detector.evaluate(current_mae=0.075, current_fpr=0.018)
    assert decay_mae["decay_detected"] is True
    assert "MAE degraded" in decay_mae["reasons"][0]

    # FPR spiked past tolerance
    decay_fpr = decay_detector.evaluate(current_mae=0.045, current_fpr=0.08)
    assert decay_fpr["decay_detected"] is True
    assert "FPR spiked" in decay_fpr["reasons"][0]


def test_model_registry_and_promotion_gate(tmp_path):
    """Verify model versioning, defensive promotion gating, and champion demotion."""
    reg_file = tmp_path / "registry.json"
    policy = PromotionGatePolicy(max_allowed_mae=0.10, max_allowed_fpr=0.05)
    registry = ModelRegistry(storage_path=reg_file, policy=policy)

    # 1. Register Champion v1.0.0
    v1 = registry.register_model(
        model_name="forecaster-test",
        version="1.0.0",
        stage=ModelStage.CHAMPION,
        metrics={"mae": 0.05, "fpr": 0.01},
    )
    assert v1.stage == ModelStage.CHAMPION
    assert registry.get_champion("forecaster-test").version == "1.0.0"

    # 2. Register inferior candidate v1.1.0 (MAE = 0.12 > max_allowed_mae 0.10)
    registry.register_model(
        model_name="forecaster-test",
        version="1.1.0",
        stage=ModelStage.CHALLENGER,
        metrics={"mae": 0.12, "fpr": 0.02},
    )
    promoted, reason = registry.promote_to_champion("forecaster-test", "1.1.0")
    assert promoted is False
    assert "Gate rejected" in reason
    # Champion remains v1.0.0
    assert registry.get_champion("forecaster-test").version == "1.0.0"

    # 3. Register superior candidate v1.2.0 (MAE = 0.035, FPR = 0.008)
    registry.register_model(
        model_name="forecaster-test",
        version="1.2.0",
        stage=ModelStage.CHALLENGER,
        metrics={"mae": 0.035, "fpr": 0.008},
    )
    promoted, reason = registry.promote_to_champion("forecaster-test", "1.2.0")
    assert promoted is True
    # Champion updated to v1.2.0, v1.0.0 demoted to ARCHIVED
    assert registry.get_champion("forecaster-test").version == "1.2.0"
    assert registry.get_model("forecaster-test", "1.0.0").stage == ModelStage.ARCHIVED


def test_automated_retraining_pipeline(tmp_path):
    """Verify automated retraining execution cycle and trigger detection."""
    registry = ModelRegistry()
    pipeline = AutomatedRetrainingPipeline(
        runs_dir="data/runs",
        registry=registry,
        models_dir=tmp_path / "models",
    )

    # Test retraining cycle
    res = pipeline.retrain(
        model_name="forecaster-retrain-test",
        trigger=RetrainingTrigger.MANUAL,
        force_promote=True,
    )
    assert res.success is True
    assert res.model_name == "forecaster-retrain-test"
    assert "mae" in res.validation_metrics
    assert res.promoted_to_champion is True

    # Check model registered
    champ = registry.get_champion("forecaster-retrain-test")
    assert champ is not None
    assert champ.version == res.new_version


def test_api_mlops_endpoints():
    """Verify MLOps REST endpoints for drift reports, model registry, and retraining."""
    # 1. Drift report
    drift_resp = client.get("/api/mlops/drift")
    assert drift_resp.status_code == 200
    drift_data = drift_resp.json()
    assert "total_features" in drift_data
    assert "drift_share" in drift_data
    assert "dataset_drift_detected" in drift_data

    # 2. Model registry listing
    models_resp = client.get("/api/mlops/models")
    assert models_resp.status_code == 200
    models_data = models_resp.json()
    assert isinstance(models_data, list)
    assert len(models_data) >= 1
    champion_found = any(m["stage"] == "champion" for m in models_data)
    assert champion_found is True

    # 3. Retraining trigger
    retrain_resp = client.post("/api/mlops/retrain?trigger=manual&force_promote=true")
    assert retrain_resp.status_code == 200
    retrain_data = retrain_resp.json()
    assert retrain_data["success"] is True
    assert "validation_metrics" in retrain_data
    assert retrain_data["promoted_to_champion"] is True
