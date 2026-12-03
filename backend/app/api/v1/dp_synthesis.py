import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import DPSynthesisRun
from app.schemas.dp_synthesis import (
    DPSynthesisRequestPayload,
    DPSynthesisRunRead,
)
from app.services.dp_synthesis_service import (
    get_dp_artifact_path,
    get_dp_run,
    run_dp_synthesis_for_version,
)

router = APIRouter(tags=["Differential Privacy"])


@router.post(
    "/datasets/{dataset_id}/versions/{version_number}/synthesize-dp",
    response_model=DPSynthesisRunRead,
    status_code=201,
)
def synthesize_dp_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    db: Session = Depends(get_db),
):
    return run_dp_synthesis_for_version(dataset_id, version_number, payload, db)


@router.get("/dp-runs", response_model=list[DPSynthesisRunRead])
def list_dp_runs(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(DPSynthesisRun)
        .order_by(DPSynthesisRun.created_at.desc())
        .limit(limit)
    ).all()


@router.get("/dp-runs/{run_id}", response_model=DPSynthesisRunRead)
def get_dp_run_detail(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_dp_run(run_id, db)


@router.get("/dp-runs/{run_id}/download")
def download_dp_synthetic_dataset(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    path, filename = get_dp_artifact_path(run_id, db)
    return FileResponse(
        path=path,
        filename=filename,
        media_type="application/octet-stream",
    )
