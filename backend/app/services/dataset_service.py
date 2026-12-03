from __future__ import annotations

from typing import Any
from uuid import uuid4


class DatasetService:
    """In-memory registry for uploaded, cleaned, and profiled datasets."""

    def __init__(self) -> None:
        self.datasets: dict[str, dict[str, Any]] = {}

    def register_dataset(self, filename: str, file_path: str) -> dict[str, Any]:
        dataset_id = str(uuid4())
        dataset = {
            "dataset_id": dataset_id,
            "filename": filename,
            "raw_file_path": file_path,
            "file_path": file_path,
            "cleaned_file_path": None,
            "status": "uploaded",
            "profile": None,
            "cleaning_report": None,
        }
        self.datasets[dataset_id] = dataset
        return dataset

    def get_dataset(self, dataset_id: str) -> dict[str, Any] | None:
        return self.datasets.get(dataset_id)

    def update_profile(
        self,
        dataset_id: str,
        profile: dict[str, Any],
        cleaned_file_path: str | None = None,
        cleaning_report: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        dataset = self.datasets.get(dataset_id)
        if dataset is None:
            raise KeyError("Dataset not found")

        dataset["status"] = "analyzed"
        dataset["profile"] = profile
        if cleaning_report is not None:
            dataset["cleaning_report"] = cleaning_report
        elif "cleaning_report" in profile:
            dataset["cleaning_report"] = profile["cleaning_report"]

        if cleaned_file_path:
            dataset["cleaned_file_path"] = cleaned_file_path
            dataset["file_path"] = cleaned_file_path

        return dataset


# Shared DatasetService instance
dataset_service = DatasetService()
