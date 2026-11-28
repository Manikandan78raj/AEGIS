"""Run-level dataset splitting and manifest manager for AEGIS.

Enforces Rule 6 and ADR-007: Partitions datasets strictly by complete chaos
experiment run, never by row or sliding window, and maintains a locked held-out
test set.
"""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class SplitManager:
    """Manages data/splits.json ensuring disjoint, run-level dataset partitions."""

    DEFAULT_SPLITS_PATH = Path("data/splits.json")

    def __init__(self, splits_file: Path | str = DEFAULT_SPLITS_PATH) -> None:
        """Initialize split manager with path to splits.json manifest."""
        self.splits_file = Path(splits_file)
        self.manifest: dict[str, Any] = self._load_or_create()

    def _load_or_create(self) -> dict[str, Any]:
        """Load existing splits manifest or initialize a new empty one."""
        if self.splits_file.exists():
            try:
                with open(self.splits_file, encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass

        default_manifest: dict[str, Any] = {
            "version": "1.0",
            "created_at": datetime.now(UTC).isoformat(),
            "test_locked": True,
            "splits": {
                "train": [],
                "val": [],
                "test": [],
            },
            "runs_metadata": {},
        }
        self._save(default_manifest)
        return default_manifest

    def _save(self, manifest: dict[str, Any] | None = None) -> None:
        """Persist splits manifest to disk."""
        data = manifest or self.manifest
        self.splits_file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.splits_file, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)

    def is_test_locked(self) -> bool:
        """Check whether the final test set is locked."""
        return bool(self.manifest.get("test_locked", True))

    def unlock_test_set_for_evaluation(self) -> None:
        """Explicitly unlock the test set for final model evaluation only."""
        self.manifest["test_locked"] = False
        self._save()

    def lock_test_set(self) -> None:
        """Lock the test set to prevent accidental leakage during development."""
        self.manifest["test_locked"] = True
        self._save()

    def assign_run(
        self,
        run_id: str,
        split: str,
        run_metadata: dict[str, Any] | None = None,
    ) -> None:
        """Assign a complete run to train, val, or test.

        Enforces strict run-level partitioning: a run can belong to only one split.

        Args:
            run_id: Unique run identifier.
            split: Target split ('train', 'val', or 'test').
            run_metadata: Optional metadata dictionary for run provenance.
        """
        if split not in {"train", "val", "test"}:
            raise ValueError(f"Invalid split '{split}'. Must be 'train', 'val', or 'test'")

        # Verify run is not already assigned to a different split
        for existing_split, runs in self.manifest["splits"].items():
            if run_id in runs and existing_split != split:
                raise ValueError(
                    f"Data leakage violation (Rule 6): run '{run_id}' already assigned to '{existing_split}'"
                )

        if run_id not in self.manifest["splits"][split]:
            self.manifest["splits"][split].append(run_id)

        meta = run_metadata or {}
        meta["split"] = split
        meta["assigned_at"] = datetime.now(UTC).isoformat()
        self.manifest["runs_metadata"][run_id] = meta

        self._save()

    def get_runs_for_split(self, split: str) -> list[str]:
        """Retrieve all run IDs assigned to a specific split."""
        if split not in self.manifest["splits"]:
            raise ValueError(f"Unknown split: {split}")
        return list(self.manifest["splits"][split])

    def validate_partition_integrity(self) -> bool:
        """Assert that all splits are strictly mutually disjoint (no overlapping runs)."""
        train_set = set(self.manifest["splits"].get("train", []))
        val_set = set(self.manifest["splits"].get("val", []))
        test_set = set(self.manifest["splits"].get("test", []))

        assert train_set.isdisjoint(val_set), "Leakage detected: train and val share runs"
        assert train_set.isdisjoint(test_set), "Leakage detected: train and test share runs"
        assert val_set.isdisjoint(test_set), "Leakage detected: val and test share runs"

        return True
