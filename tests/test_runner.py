"""Unit tests for experiment runner and run-level split manager."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from backend.data_factory.runner import ExperimentRunner
from backend.data_factory.splits import SplitManager
from features.schemas import ServiceFeatureVector, ServiceLogEvent, ServiceMetricPoint


class TestSplitManager:
    """Tests for run-level split management and leakage prevention."""

    def test_run_assignment_and_partition_integrity(self, tmp_path: Path):
        splits_file = tmp_path / "splits.json"
        mgr = SplitManager(splits_file=splits_file)

        mgr.assign_run("run_001", "train", {"fault": "memleak"})
        mgr.assign_run("run_002", "val", {"fault": "cpustress"})
        mgr.assign_run("run_003", "test", {"fault": "latency"})

        assert mgr.get_runs_for_split("train") == ["run_001"]
        assert mgr.get_runs_for_split("val") == ["run_002"]
        assert mgr.get_runs_for_split("test") == ["run_003"]
        assert mgr.validate_partition_integrity() is True

    def test_data_leakage_rejection(self, tmp_path: Path):
        splits_file = tmp_path / "splits.json"
        mgr = SplitManager(splits_file=splits_file)

        mgr.assign_run("run_100", "train")

        # Attempting to assign run_100 to 'val' must raise ValueError (Rule 6)
        with pytest.raises(ValueError, match="Data leakage violation"):
            mgr.assign_run("run_100", "val")

    def test_test_set_lock(self, tmp_path: Path):
        splits_file = tmp_path / "splits.json"
        mgr = SplitManager(splits_file=splits_file)
        assert mgr.is_test_locked() is True

        mgr.unlock_test_set_for_evaluation()
        assert mgr.is_test_locked() is False

        mgr.lock_test_set()
        assert mgr.is_test_locked() is True


class TestExperimentRunner:
    """Tests for experiment runner lifecycle and file generation."""

    def test_runner_mock_lifecycle(self, tmp_path: Path):
        output_dir = tmp_path / "runs"
        splits_file = tmp_path / "splits.json"

        mock_k8s = MagicMock()
        mock_prom = MagicMock()
        mock_loki = MagicMock()
        mock_pipeline = MagicMock()
        split_mgr = SplitManager(splits_file=splits_file)

        mock_prom.query_instant.return_value = [{"value": [1000, "1"]}]

        # Mock telemetry
        mock_prom.fetch_service_metrics_range.return_value = {
            "frontend": [
                ServiceMetricPoint(
                    timestamp=1000.0,
                    service="frontend",
                    memory_working_set_bytes=50000000.0,
                    memory_limit_bytes=100000000.0,
                    cpu_usage_cores=0.1,
                )
            ]
        }
        mock_loki.fetch_service_logs_range.return_value = {
            "frontend": [
                ServiceLogEvent(
                    timestamp=1000.0,
                    service="frontend",
                    message="HTTP 200 OK",
                )
            ]
        }

        # Mock feature vector
        mock_vec = ServiceFeatureVector(
            timestamp=1000.0,
            service="frontend",
            window_duration_seconds=300.0,
            memory_working_set_bytes=50000000.0,
            memory_limit_bytes=100000000.0,
            memory_percent=50.0,
            memory_slope_bytes_per_sec=0.0,
            memory_slope_mib_per_min=0.0,
            cpu_usage_cores=0.1,
            cpu_throttling_ratio=0.0,
            restart_count=0,
            request_rate=10.0,
            error_rate=0.0,
            p95_latency_ms=5.0,
            seconds_since_last_deploy=0.0,
        )
        mock_pipeline.extract_service_features.return_value = mock_vec

        import pandas as pd

        mock_pipeline.extract_features_dataframe.return_value = pd.DataFrame([mock_vec.to_dict()])

        mock_injector = MagicMock()
        mock_injector.inject.return_value = {
            "fault_type": "benign_deploy",
            "target_service": "frontend",
        }
        mock_injector.recover.return_value = {"status": "recovered"}

        runner = ExperimentRunner(
            output_dir=output_dir,
            k8s_client=mock_k8s,
            prom_client=mock_prom,
            loki_client=mock_loki,
            feature_pipeline=mock_pipeline,
            split_manager=split_mgr,
            services=["frontend"],
        )

        metadata = runner.run_experiment(
            run_id="test_run_001",
            run_type="benign",
            fault_injector=mock_injector,
            warmup_seconds=0,
            observation_seconds=0,
            stabilization_seconds=0,
            assigned_split="train",
        )

        assert metadata["run_id"] == "test_run_001"
        assert metadata["split"] == "train"

        run_folder = output_dir / "test_run_001"
        assert run_folder.exists()
        assert (run_folder / "metrics.parquet").exists()
        assert (run_folder / "logs.parquet").exists()
        assert (run_folder / "features.parquet").exists()
        assert (run_folder / "metadata.json").exists()

        # Check metadata content
        with open(run_folder / "metadata.json", encoding="utf-8") as f:
            meta_json = json.load(f)
            assert meta_json["run_id"] == "test_run_001"
            assert meta_json["total_metric_samples"] == 1
            assert meta_json["total_log_events"] == 1

        # Check split assignment
        assert split_mgr.get_runs_for_split("train") == ["test_run_001"]
