"""Failure Forecaster package for AEGIS (Model 1).

Implements the Baseline Ladder (Rule 5 & ADR-005):
- Tier 0: Static Threshold Alerting
- Tier 1: Linear Extrapolation (predict_linear)
- Tier 2: XGBoost Tabular Classifier & Regressor
- Tier 3: LSTM / GRU Sequence Model
"""

from training.forecaster.base import BaseForecaster, ForecasterPrediction
from training.forecaster.dataset import ForecasterDatasetBuilder
from training.forecaster.evaluation import (
    ForecasterEvaluationReport,
    evaluate_forecaster_predictions,
)
from training.forecaster.tier0_static import StaticThresholdForecaster
from training.forecaster.tier1_linear import LinearExtrapolationForecaster
from training.forecaster.tier2_xgboost import XGBoostForecaster
from training.forecaster.tier3_lstm import LSTMForecaster

__all__ = [
    "BaseForecaster",
    "ForecasterPrediction",
    "StaticThresholdForecaster",
    "LinearExtrapolationForecaster",
    "XGBoostForecaster",
    "LSTMForecaster",
    "ForecasterDatasetBuilder",
    "ForecasterEvaluationReport",
    "evaluate_forecaster_predictions",
]
