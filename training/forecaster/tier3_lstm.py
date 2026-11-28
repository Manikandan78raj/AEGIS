"""Tier 3 Advanced Sequence Model: LSTM Failure Forecaster for AEGIS.

Enforces Rule 5 (The Baseline Ladder) and Rule 7 (Zero Train/Serve Skew).
Takes temporal sequences of consecutive 15-second feature vectors (L=12 windows = 3 minutes)
and predicts failure probability within horizon and estimated time-to-failure.
"""

from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import torch
import torch.nn as nn
from sklearn.preprocessing import StandardScaler

from features.schemas import ServiceFeatureVector
from training.forecaster.base import BaseForecaster, ForecasterPrediction
from training.forecaster.tier2_xgboost import FEATURE_COLUMNS


class LSTMPredictorModule(nn.Module):
    """PyTorch LSTM architecture with multi-task prediction heads (classification + regression)."""

    def __init__(
        self,
        input_dim: int = 17,
        hidden_dim: int = 64,
        num_layers: int = 2,
        dropout: float = 0.1,
    ) -> None:
        """Initialize LSTM module."""
        super().__init__()
        self.input_dim = input_dim
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers

        self.lstm = nn.LSTM(
            input_size=input_dim,
            hidden_size=hidden_dim,
            num_layers=num_layers,
            batch_first=True,
            dropout=dropout if num_layers > 1 else 0.0,
        )

        # Classification Head: Risk Score P(failure within horizon) in [0, 1]
        self.classifier = nn.Sequential(
            nn.Linear(hidden_dim, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, 1),
            nn.Sigmoid(),
        )

        # Regression Head: Predicted Time-To-Failure (seconds) >= 0
        self.regressor = nn.Sequential(
            nn.Linear(hidden_dim, 32),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(32, 1),
            nn.ReLU(),
        )

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """Forward pass over sequence tensor.

        Args:
            x: Tensor of shape (batch_size, seq_len, input_dim).

        Returns:
            Tuple of (risk_score, time_to_failure):
              - risk_score: shape (batch_size, 1), values in [0, 1]
              - time_to_failure: shape (batch_size, 1), values >= 0
        """
        lstm_out, _ = self.lstm(x)
        last_step = lstm_out[:, -1, :]

        risk = self.classifier(last_step)
        ttf = self.regressor(last_step)
        return risk, ttf


class LSTMForecaster(BaseForecaster):
    """Tier 3 Advanced Sequence Forecaster using a PyTorch LSTM.

    Maintains rolling historical state per service for single-vector online inference,
    and supports batch sequence and DataFrame prediction for offline evaluation.
    """

    def __init__(
        self,
        horizon_seconds: float = 600.0,
        alert_threshold: float = 0.50,
        seq_len: int = 12,
        hidden_dim: int = 64,
        num_layers: int = 2,
        dropout: float = 0.1,
        model_file: Path | str | None = None,
    ) -> None:
        """Initialize LSTM forecaster."""
        super().__init__(
            model_name="lstm_sequence_forecaster",
            model_tier="tier3_lstm",
            horizon_seconds=horizon_seconds,
            alert_threshold=alert_threshold,
        )
        self.seq_len = seq_len
        self.hidden_dim = hidden_dim
        self.num_layers = num_layers
        self.dropout = dropout
        self.feature_columns = list(FEATURE_COLUMNS)

        self.model = LSTMPredictorModule(
            input_dim=len(self.feature_columns),
            hidden_dim=hidden_dim,
            num_layers=num_layers,
            dropout=dropout,
        )
        self.scaler = StandardScaler()
        self.is_trained = False

        # Online inference buffers: service -> deque of normalized feature vectors
        self._buffers: dict[str, deque[np.ndarray]] = {}

        if model_file and Path(model_file).exists():
            self.load(model_file)

    def reset_buffers(self) -> None:
        """Clear all per-service sequence history buffers."""
        self._buffers.clear()

    def fit(
        self,
        X: np.ndarray,
        y_cls: np.ndarray,
        y_reg: np.ndarray | None = None,
        epochs: int = 25,
        batch_size: int = 64,
        learning_rate: float = 0.001,
        weight_decay: float = 1e-4,
    ) -> dict[str, list[float]]:
        """Fit the LSTM model on sequence arrays.

        Args:
            X: Array of shape (N, seq_len, num_features).
            y_cls: Array of shape (N,) with binary failure horizon targets.
            y_reg: Array of shape (N,) with continuous TTF targets. If None, derives from y_cls.
            epochs: Number of training epochs.
            batch_size: Mini-batch size.
            learning_rate: Adam optimizer learning rate.
            weight_decay: L2 regularization weight decay.

        Returns:
            Dictionary containing loss histories across epochs.
        """
        N, seq_len, num_features = X.shape
        if num_features != len(self.feature_columns):
            raise ValueError(f"Expected {len(self.feature_columns)} features, got {num_features}")

        # Fit standard scaler on flattened temporal features
        X_flat = X.reshape(-1, num_features)
        self.scaler.fit(X_flat)
        X_scaled = self.scaler.transform(X_flat).reshape(N, seq_len, num_features)

        if y_reg is None:
            y_reg = np.where(y_cls == 1, 0.0, self.horizon_seconds)

        tensor_x = torch.from_numpy(X_scaled.astype(np.float32))
        tensor_y_cls = torch.from_numpy(y_cls.astype(np.float32)).unsqueeze(1)
        tensor_y_reg = torch.from_numpy(y_reg.astype(np.float32)).unsqueeze(1)

        dataset = torch.utils.data.TensorDataset(tensor_x, tensor_y_cls, tensor_y_reg)
        loader = torch.utils.data.DataLoader(dataset, batch_size=batch_size, shuffle=True)

        optimizer = torch.optim.Adam(
            self.model.parameters(), lr=learning_rate, weight_decay=weight_decay
        )
        bce_loss = nn.BCELoss()
        reg_loss = nn.SmoothL1Loss()

        self.model.train()
        history: dict[str, list[float]] = {"loss": [], "cls_loss": [], "reg_loss": []}

        for _ in range(epochs):
            epoch_loss = 0.0
            epoch_cls = 0.0
            epoch_reg = 0.0

            for bx, by_cls, by_reg in loader:
                optimizer.zero_grad()
                pred_risk, pred_ttf = self.model(bx)

                loss_c = bce_loss(pred_risk, by_cls)
                loss_r = reg_loss(pred_ttf / self.horizon_seconds, by_reg / self.horizon_seconds)

                total_loss = loss_c + 0.5 * loss_r
                total_loss.backward()
                optimizer.step()

                batch_n = len(bx)
                epoch_loss += total_loss.item() * batch_n
                epoch_cls += loss_c.item() * batch_n
                epoch_reg += loss_r.item() * batch_n

            history["loss"].append(epoch_loss / max(1, N))
            history["cls_loss"].append(epoch_cls / max(1, N))
            history["reg_loss"].append(epoch_reg / max(1, N))

        self.model.eval()
        self.is_trained = True
        return history

    def predict_vector(self, vector: ServiceFeatureVector) -> ForecasterPrediction:
        """Predict risk score and failure horizon for a single ServiceFeatureVector."""
        raw_vals = np.array(
            [getattr(vector, col) for col in self.feature_columns], dtype=np.float32
        )

        if self.is_trained:
            norm_vals = self.scaler.transform(raw_vals.reshape(1, -1))[0]
        else:
            norm_vals = raw_vals

        svc = vector.service
        if svc not in self._buffers:
            self._buffers[svc] = deque(maxlen=self.seq_len)

        buf = self._buffers[svc]
        buf.append(norm_vals)

        curr_len = len(buf)
        if curr_len < self.seq_len:
            pad_len = self.seq_len - curr_len
            first = buf[0]
            padded_seq = [first] * pad_len + list(buf)
        else:
            padded_seq = list(buf)

        seq_tensor = torch.from_numpy(np.array([padded_seq], dtype=np.float32))

        self.model.eval()
        with torch.no_grad():
            risk_tensor, ttf_tensor = self.model(seq_tensor)
            risk_score = float(risk_tensor.item())
            pred_ttf = float(ttf_tensor.item())

        is_alert = risk_score >= self.alert_threshold

        reason_parts = []
        if is_alert:
            if vector.memory_percent >= 85.0:
                reason_parts.append(f"memory_percent={vector.memory_percent:.1f}%")
            if vector.restart_count > 0:
                reason_parts.append(f"restarts={vector.restart_count}")
            if vector.cpu_throttling_ratio >= 0.50:
                reason_parts.append(f"cpu_throttling={vector.cpu_throttling_ratio:.1%}")
            if vector.error_rate >= 0.05:
                reason_parts.append(f"error_rate={vector.error_rate:.1%}")
            if not reason_parts:
                reason_parts.append(f"lstm_sequence_anomaly(risk={risk_score:.2f})")
            alert_reason = " | ".join(reason_parts)
        else:
            alert_reason = "normal"

        return ForecasterPrediction(
            service=vector.service,
            timestamp=vector.timestamp,
            risk_score=risk_score,
            is_alert=is_alert,
            predicted_time_to_failure_seconds=pred_ttf if is_alert else None,
            alert_reason=alert_reason,
            model_name=self.model_name,
            model_tier=self.model_tier,
        )

    def predict_sequences(
        self,
        X: np.ndarray,
        metadata: list[dict[str, Any]],
    ) -> list[ForecasterPrediction]:
        """Predict over a batch of pre-collated sequence windows.

        Args:
            X: Array of shape (N, seq_len, num_features).
            metadata: List of length N dicts with keys 'service', 'timestamp'.

        Returns:
            List of ForecasterPrediction objects.
        """
        N, seq_len, num_features = X.shape
        if N == 0:
            return []

        if self.is_trained:
            X_flat = X.reshape(-1, num_features)
            X_scaled = self.scaler.transform(X_flat).reshape(N, seq_len, num_features)
        else:
            X_scaled = X

        tensor_x = torch.from_numpy(X_scaled.astype(np.float32))

        self.model.eval()
        with torch.no_grad():
            risk_tensor, ttf_tensor = self.model(tensor_x)
            risk_arr = risk_tensor.squeeze(1).numpy()
            ttf_arr = ttf_tensor.squeeze(1).numpy()

        predictions = []
        for i in range(N):
            meta = metadata[i] if i < len(metadata) else {}
            svc = meta.get("service", "unknown")
            ts = meta.get("timestamp", 0.0)
            risk_score = float(risk_arr[i])
            pred_ttf = float(ttf_arr[i])
            is_alert = risk_score >= self.alert_threshold

            predictions.append(
                ForecasterPrediction(
                    service=svc,
                    timestamp=ts,
                    risk_score=risk_score,
                    is_alert=is_alert,
                    predicted_time_to_failure_seconds=pred_ttf if is_alert else None,
                    alert_reason=f"lstm_sequence_risk={risk_score:.2f}" if is_alert else "normal",
                    model_name=self.model_name,
                    model_tier=self.model_tier,
                )
            )

        return predictions

    def predict_dataframe(self, df: pd.DataFrame) -> list[ForecasterPrediction]:
        """Predict over a DataFrame of feature vectors, preserving sequence order per service."""
        if df.empty:
            return []

        self.reset_buffers()
        # Sort by run_id (if present), service, timestamp to ensure correct temporal sequence
        sort_cols = ["service", "timestamp"]
        if "run_id" in df.columns:
            sort_cols = ["run_id"] + sort_cols

        df_sorted = df.sort_values(by=sort_cols).reset_index(drop=True)
        return super().predict_dataframe(df_sorted)

    def save(self, path: Path | str) -> None:
        """Save model weights, scaler parameters, and architecture configuration to disk."""
        if not self.is_trained:
            raise RuntimeError("Cannot save untrained LSTMForecaster")
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)

        payload = {
            "model_state_dict": self.model.state_dict(),
            "scaler_mean": self.scaler.mean_.tolist() if hasattr(self.scaler, "mean_") else None,
            "scaler_scale": self.scaler.scale_.tolist() if hasattr(self.scaler, "scale_") else None,
            "config": {
                "horizon_seconds": self.horizon_seconds,
                "alert_threshold": self.alert_threshold,
                "seq_len": self.seq_len,
                "hidden_dim": self.hidden_dim,
                "num_layers": self.num_layers,
                "dropout": self.dropout,
                "feature_columns": self.feature_columns,
            },
        }
        torch.save(payload, str(p))

    def load(self, path: Path | str) -> None:
        """Load model weights, scaler parameters, and configuration from disk."""
        p = Path(path)
        payload = torch.load(str(p), map_location="cpu", weights_only=False)

        cfg = payload["config"]
        self.horizon_seconds = float(cfg["horizon_seconds"])
        self.alert_threshold = float(cfg["alert_threshold"])
        self.seq_len = int(cfg["seq_len"])
        self.hidden_dim = int(cfg["hidden_dim"])
        self.num_layers = int(cfg["num_layers"])
        self.dropout = float(cfg["dropout"])
        self.feature_columns = list(cfg["feature_columns"])

        self.model = LSTMPredictorModule(
            input_dim=len(self.feature_columns),
            hidden_dim=self.hidden_dim,
            num_layers=self.num_layers,
            dropout=self.dropout,
        )
        self.model.load_state_dict(payload["model_state_dict"])
        self.model.eval()

        self.scaler = StandardScaler()
        if payload["scaler_mean"] is not None and payload["scaler_scale"] is not None:
            self.scaler.mean_ = np.array(payload["scaler_mean"], dtype=np.float64)
            self.scaler.scale_ = np.array(payload["scaler_scale"], dtype=np.float64)
            self.scaler.var_ = self.scaler.scale_**2
            self.scaler.n_samples_seen_ = 1000

        self.is_trained = True
        self.reset_buffers()
