import os
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.auth import get_optional_user
from app.core.database import get_db
from app.models import DatasetRecord, User

from app.services.dataset_service import dataset_service
from app.agents.dataset_agent import DatasetUnderstandingAgent

dataset_agent = DatasetUnderstandingAgent()

router = APIRouter(
    prefix="/api",
    tags=["Dataset"]
)

UPLOAD_DIR = (
    Path(__file__).resolve().parents[2]
    / "uploads"
)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_EXTENSIONS = {".csv", ".xlsx", ".xls"}
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", str(25 * 1024 * 1024)))


@router.post("/upload")
async def upload_dataset(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User | None = Depends(get_optional_user),
):

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No filename provided"
        )

    extension = Path(file.filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Only CSV and Excel files are supported"
        )

    safe_filename = Path(file.filename).name
    stored_filename = f"{uuid4().hex}{Path(safe_filename).suffix.lower()}"
    file_path = (UPLOAD_DIR / stored_filename).resolve()

    try:
        with file_path.open("wb") as buffer:
            written = 0
            while chunk := await file.read(1024 * 1024):
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    buffer.close()
                    file_path.unlink(missing_ok=True)
                    raise HTTPException(
                        status_code=413,
                        detail="Uploaded file exceeds the configured size limit",
                    )
                buffer.write(chunk)

    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Failed to save file: {str(exc)}"
        )

    dataset = dataset_service.register_dataset(
        filename=safe_filename,
        file_path=str(file_path)
    )

    record = DatasetRecord(
        id=dataset["dataset_id"],
        user_id=user.id if user else None,
        filename=safe_filename,
        file_path=str(file_path),
        status="uploaded",
    )
    db.add(record)
    db.commit()

    return {
        "status": "success",
        "dataset_id": dataset["dataset_id"],
        "filename": safe_filename,
        "file_path": dataset["file_path"],
        "dataset_status": dataset["status"]
    }

@router.post("/dataset/{dataset_id}/analyze")
def analyze_dataset(
    dataset_id: str,
    db: Session = Depends(get_db),
):

    dataset = dataset_service.get_dataset(dataset_id)

    if dataset is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

    try:
        profile = dataset_agent.analyze(
            dataset["file_path"]
        )

    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Dataset analysis failed: {str(exc)}"
        )

    updated_dataset = dataset_service.update_profile(
        dataset_id,
        profile
    )

    db_record = db.query(DatasetRecord).filter(
        DatasetRecord.id == dataset_id
    ).first()
    if db_record:
        db_record.status = "analyzed"
        db_record.profile = profile
        db.commit()

    return updated_dataset

@router.get("/dataset/{dataset_id}")
def get_dataset(dataset_id: str):

    dataset = dataset_service.get_dataset(dataset_id)

    if dataset is None:
        raise HTTPException(
            status_code=404,
            detail="Dataset not found"
        )

    return dataset