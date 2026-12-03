from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.agents.dataset_agent import DatasetUnderstandingAgent
from app.services.dataset_service import dataset_service

router = APIRouter(prefix="/api", tags=["Dataset"])
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
dataset_agent = DatasetUnderstandingAgent()


@router.post("/upload")
async def upload_dataset(file: UploadFile = File(...)):
    if not file.filename:
        raise HTTPException(400, "No filename provided")
    extension = Path(file.filename).suffix.lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, "Only CSV and Excel files (.csv, .xlsx, .xls) are supported")

    safe_name = f"{uuid4().hex}_{Path(file.filename).name}"
    file_path = UPLOAD_DIR / safe_name
    total_bytes = 0
    try:
        with file_path.open("wb") as buffer:
            while chunk := await file.read(1024 * 1024):
                total_bytes += len(chunk)
                buffer.write(chunk)
        if total_bytes == 0:
            file_path.unlink(missing_ok=True)
            raise HTTPException(400, "Uploaded file is empty")
        dataset = dataset_service.register_dataset(file.filename, str(file_path))
        return {
            "status": "success",
            "dataset_id": dataset["dataset_id"],
            "filename": dataset["filename"],
            "file_size_bytes": total_bytes,
            "dataset_status": dataset["status"],
        }
    except HTTPException:
        raise
    except Exception as exc:
        file_path.unlink(missing_ok=True)
        raise HTTPException(500, f"Failed to save file: {exc}")


@router.post("/dataset/{dataset_id}/analyze")
def analyze_dataset(dataset_id: str):
    dataset = dataset_service.get_dataset(dataset_id)
    if not dataset:
        raise HTTPException(404, "Dataset not found")
    try:
        raw_path = dataset.get("raw_file_path") or dataset["file_path"]
        cleaned_path = UPLOAD_DIR / f"cleaned_{dataset_id}.csv"
        profile = dataset_agent.analyze(raw_path, cleaned_output_path=str(cleaned_path))
        updated = dataset_service.update_profile(
            dataset_id,
            profile,
            cleaned_file_path=profile.get("cleaned_file_path"),
            cleaning_report=profile.get("cleaning_report"),
        )
        return updated
    except ValueError as exc:
        raise HTTPException(400, f"Invalid dataset: {exc}")
    except Exception as exc:
        raise HTTPException(500, f"Dataset analysis failed: {exc}")


@router.get("/dataset/{dataset_id}")
def get_dataset(dataset_id: str):
    dataset = dataset_service.get_dataset(dataset_id)
    if not dataset:
        raise HTTPException(404, "Dataset not found")
    return dataset
