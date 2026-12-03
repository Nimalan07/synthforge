import uuid

from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import PrivacyEvaluationRun
from app.schemas.privacy import PrivacyEvaluationRequest, PrivacyEvaluationRunRead
from app.services.privacy_service import (
    _serialize_privacy,
    get_privacy_run,
    list_privacy_runs_for_synthesis,
    run_privacy_evaluation,
)

router = APIRouter(tags=["Privacy Evaluation"])


@router.post(
    "/synthesis-runs/{run_id}/evaluate-privacy",
    response_model=PrivacyEvaluationRunRead,
    status_code=201,
)
def evaluate_synthesis_privacy(
    run_id: uuid.UUID,
    payload: PrivacyEvaluationRequest = Body(default_factory=PrivacyEvaluationRequest),
    db: Session = Depends(get_db),
):
    return run_privacy_evaluation(run_id, payload, db)


@router.get("/privacy-runs", response_model=list[PrivacyEvaluationRunRead])
def list_all_privacy_runs(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    runs = db.scalars(
        select(PrivacyEvaluationRun)
        .order_by(PrivacyEvaluationRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_serialize_privacy(r) for r in runs]


@router.get("/privacy-runs/{privacy_id}", response_model=PrivacyEvaluationRunRead)
def get_privacy_run_detail(
    privacy_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_privacy_run(privacy_id, db)


@router.get(
    "/synthesis-runs/{run_id}/privacy-evaluations",
    response_model=list[PrivacyEvaluationRunRead],
)
def list_synthesis_privacy_evaluations(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return list_privacy_runs_for_synthesis(run_id, db)
