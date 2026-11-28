"""Dataset builder and labeling pipeline for Failure Forecaster training.

Loads runs from data/runs/ respecting run-level splits (Rule 6) and labels
each sliding feature window with ground-truth failure horizons.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd

from backend.data_factory.splits import SplitManager


class ForecasterDatasetBuilder:
    """Builds tabular training and evaluation datasets from recorded chaos runs."""

    def __init__(
        self,
        runs_dir: Path | str = "data/runs",
        split_manager: SplitManager | None = None,
        horizon_seconds: float = 600.0,
    ) -> None:
        """Initialize dataset builder."""
        self.runs_dir = Path(runs_dir)
        self.split_manager = split_manager or SplitManager()
        self.horizon_seconds = horizon_seconds

    def load_split_dataframe(
        self,
        split: str,
    ) -> pd.DataFrame:
        """Load and label all feature vectors for a specific split ('train', 'val', 'test').

        Enforces Rule 6: Strictly uses only complete runs assigned to the requested split.

        Args:
            split: Target split ('train', 'val', 'test').

        Returns:
            Pandas DataFrame containing features plus 'label_failure_within_horizon'
            and 'time_to_failure_seconds' columns.
        """
        run_ids = self.split_manager.get_runs_for_split(split)
        frames = []

        for r_id in run_ids:
            run_path = self.runs_dir / r_id
            feats_file = run_path / "features.parquet"
            meta_file = run_path / "metadata.json"

            if not feats_file.exists() or not meta_file.exists():
                continue

            try:
                df_feats = pd.read_parquet(feats_file)
                with open(meta_file, encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                continue

            if df_feats.empty:
                continue

            df_labeled = self._label_run_features(df_feats, meta)
            df_labeled["run_id"] = r_id
            df_labeled["split"] = split
            frames.append(df_labeled)

        if not frames:
            return pd.DataFrame()

        return pd.concat(frames, ignore_index=True)

    def _label_run_features(
        self,
        df: pd.DataFrame,
        meta: dict,
    ) -> pd.DataFrame:
        """Label each feature window with time-to-failure and binary horizon label."""
        df = df.copy()
        fault_meta = meta.get("fault_metadata", {})
        fault_type = fault_meta.get("fault_type", "none")
        target_service = fault_meta.get("target_service", "none")
        inject_time = meta.get("inject_time")
        recover_time = meta.get("recover_time", meta.get("end_time"))

        labels = []
        ttfs = []

        is_fault_run = fault_type not in {"none", "benign_deploy"}

        for _, row in df.iterrows():
            ts = float(row["timestamp"])
            svc = str(row["service"])

            # A window is positive if:
            # 1. This is a fault run affecting this service
            # 2. Injection has started (or failure is imminent)
            # 3. Window timestamp is within horizon of the failure event
            if is_fault_run and svc == target_service and inject_time is not None:
                # Failure event horizon begins at injection and ends at recovery
                failure_event_time = recover_time or (inject_time + 300.0)

                if inject_time <= ts <= failure_event_time:
                    remaining = max(0.0, failure_event_time - ts)
                    if remaining <= self.horizon_seconds:
                        labels.append(1)
                        ttfs.append(remaining)
                        continue

            # Default: negative window (healthy)
            labels.append(0)
            ttfs.append(self.horizon_seconds)

        df["label_failure_within_horizon"] = np.array(labels, dtype=int)
        df["time_to_failure_seconds"] = np.array(ttfs, dtype=float)

        return df

    def create_sequences(
        self,
        df: pd.DataFrame,
        feature_columns: list[str],
        seq_len: int = 12,
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray, list[dict]]:
        """Extract sliding sequence windows of length `seq_len` for sequence forecasters (LSTM).

        Groups records strictly by (run_id, service) to prevent temporal sequence bleeding across runs
        or services. Pads early steps with the initial observation to avoid dropping valid windows.

        Args:
            df: DataFrame produced by `load_split_dataframe`.
            feature_columns: Ordered list of numerical feature columns.
            seq_len: Number of historical consecutive time windows (default: 12 = 3 minutes).

        Returns:
            Tuple of (X, y_cls, y_reg, metadata):
              - X: float32 array of shape (N, seq_len, len(feature_columns))
              - y_cls: float32 array of shape (N,) with binary failure labels
              - y_reg: float32 array of shape (N,) with continuous time-to-failure seconds
              - metadata: list of dicts with 'run_id', 'service', and 'timestamp'
        """
        if df.empty:
            return (
                np.empty((0, seq_len, len(feature_columns)), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                [],
            )

        X_list = []
        y_cls_list = []
        y_reg_list = []
        meta_list = []

        # Sort to ensure strictly monotonic temporal ordering within each run/service
        df_sorted = df.sort_values(by=["run_id", "service", "timestamp"]).reset_index(drop=True)
        groups = df_sorted.groupby(["run_id", "service"], sort=False)

        for (run_id, service), group in groups:
            feat_values = group[feature_columns].to_numpy(dtype=np.float32)
            cls_targets = group["label_failure_within_horizon"].to_numpy(dtype=np.float32)
            reg_targets = group["time_to_failure_seconds"].to_numpy(dtype=np.float32)
            timestamps = group["timestamp"].to_numpy(dtype=np.float64)

            n_samples = len(group)
            for i in range(n_samples):
                if i + 1 < seq_len:
                    # Left-pad with first observation
                    pad_len = seq_len - (i + 1)
                    first_row = feat_values[0:1]
                    padding = np.repeat(first_row, pad_len, axis=0)
                    window = np.concatenate([padding, feat_values[: i + 1]], axis=0)
                else:
                    window = feat_values[i + 1 - seq_len : i + 1]

                X_list.append(window)
                y_cls_list.append(cls_targets[i])
                y_reg_list.append(reg_targets[i])
                meta_list.append(
                    {
                        "run_id": run_id,
                        "service": service,
                        "timestamp": timestamps[i],
                    }
                )

        if not X_list:
            return (
                np.empty((0, seq_len, len(feature_columns)), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                np.empty((0,), dtype=np.float32),
                [],
            )

        X_arr = np.array(X_list, dtype=np.float32)
        y_cls_arr = np.array(y_cls_list, dtype=np.float32)
        y_reg_arr = np.array(y_reg_list, dtype=np.float32)

        return X_arr, y_cls_arr, y_reg_arr, meta_list
