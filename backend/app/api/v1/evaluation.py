import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import EvaluationRun
from app.schemas.evaluation import EvaluationRunRead
from app.services.evaluation_service import (
    _serialize_evaluation,
    get_evaluation_run,
    list_evaluations_for_synthesis,
    run_evaluation_for_synthesis,
)

router = APIRouter(tags=["Evaluation"])


@router.post(
    "/synthesis-runs/{run_id}/evaluate",
    response_model=EvaluationRunRead,
    status_code=201,
)
def evaluate_synthesis_run(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return run_evaluation_for_synthesis(run_id, db)


@router.get("/evaluation-runs", response_model=list[EvaluationRunRead])
def list_all_evaluation_runs(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    runs = db.scalars(
        select(EvaluationRun)
        .order_by(EvaluationRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_serialize_evaluation(r) for r in runs]


@router.get(
    "/evaluation-runs/{evaluation_id}",
    response_model=EvaluationRunRead,
)
def get_evaluation_detail(
    evaluation_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_evaluation_run(evaluation_id, db)


@router.get(
    "/synthesis-runs/{run_id}/evaluations",
    response_model=list[EvaluationRunRead],
)
def list_synthesis_evaluations(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return list_evaluations_for_synthesis(run_id, db)
