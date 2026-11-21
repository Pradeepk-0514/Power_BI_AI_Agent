from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.auth import get_current_user
from app.core.database import get_db
from app.models import DashboardRecord, DatasetRecord, User


router = APIRouter(prefix="/api", tags=["History"])


class SaveDashboardRequest(BaseModel):
    dataset_id: str
    title: str
    configuration: dict


@router.get("/datasets")
def list_datasets(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    records = db.query(DatasetRecord).filter(
        DatasetRecord.user_id == user.id
    ).order_by(DatasetRecord.created_at.desc()).all()
    return [
        {
            "dataset_id": record.id,
            "filename": record.filename,
            "status": record.status,
            "profile": record.profile,
            "created_at": record.created_at.isoformat(),
        }
        for record in records
    ]


@router.delete("/datasets/{dataset_id}")
def delete_dataset(
    dataset_id: str,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = db.query(DatasetRecord).filter(
        DatasetRecord.id == dataset_id,
        DatasetRecord.user_id == user.id,
    ).first()
    if record is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    db.delete(record)
    db.commit()
    return {"status": "deleted", "dataset_id": dataset_id}


@router.post("/dashboards")
def save_dashboard(
    request: SaveDashboardRequest,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = DashboardRecord(
        user_id=user.id,
        dataset_id=request.dataset_id,
        title=request.title,
        configuration=request.configuration,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return {
        "dashboard_id": record.id,
        "dataset_id": record.dataset_id,
        "title": record.title,
        "configuration": record.configuration,
        "created_at": record.created_at.isoformat(),
    }


@router.get("/dashboards")
def list_dashboards(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    records = db.query(DashboardRecord).filter(
        DashboardRecord.user_id == user.id
    ).order_by(DashboardRecord.created_at.desc()).all()
    return [
        {
            "dashboard_id": record.id,
            "dataset_id": record.dataset_id,
            "title": record.title,
            "configuration": record.configuration,
            "created_at": record.created_at.isoformat(),
        }
        for record in records
    ]


@router.get("/dashboards/{dashboard_id}")
def get_dashboard(
    dashboard_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    record = db.query(DashboardRecord).filter(
        DashboardRecord.id == dashboard_id,
        DashboardRecord.user_id == user.id,
    ).first()
    if record is None:
        raise HTTPException(status_code=404, detail="Dashboard not found")
    return {
        "dashboard_id": record.id,
        "dataset_id": record.dataset_id,
        "title": record.title,
        "configuration": record.configuration,
        "created_at": record.created_at.isoformat(),
    }
