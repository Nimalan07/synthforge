import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import SynthesisRun
from app.schemas.synthesis import (
    AlgorithmInfo,
    SynthesisRequestPayload,
    SynthesisRunRead,
)
from app.services.synthesis_service import (
    get_available_algorithms,
    get_synthesis_run,
    get_synthetic_artifact_path,
    list_synthesis_runs,
    run_synthesis_for_version,
)

router = APIRouter(tags=["Synthesis"])


@router.get("/synthesis/algorithms", response_model=list[AlgorithmInfo])
def list_synthesis_algorithms():
    return get_available_algorithms()


@router.post(
    "/datasets/{dataset_id}/versions/{version_number}/synthesize",
    response_model=SynthesisRunRead,
    status_code=201,
)
def synthesize_dataset_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: SynthesisRequestPayload,
    db: Session = Depends(get_db),
):
    return run_synthesis_for_version(dataset_id, version_number, payload, db)


@router.get(
    "/datasets/{dataset_id}/versions/{version_number}/synthesis-runs",
    response_model=list[SynthesisRunRead],
)
def get_version_synthesis_runs(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session = Depends(get_db),
):
    return list_synthesis_runs(dataset_id, version_number, db)


@router.get("/synthesis-runs", response_model=list[SynthesisRunRead])
def list_all_synthesis_runs(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(SynthesisRun)
        .order_by(SynthesisRun.created_at.desc())
        .limit(limit)
    ).all()


@router.get("/synthesis-runs/{run_id}", response_model=SynthesisRunRead)
def get_synthesis_run_detail(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_synthesis_run(run_id, db)


@router.get("/synthesis-runs/{run_id}/download")
def download_synthetic_dataset(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    path, filename = get_synthetic_artifact_path(run_id, db)
    return FileResponse(
        path=path,
        filename=filename,
        media_type="application/octet-stream",
    )
