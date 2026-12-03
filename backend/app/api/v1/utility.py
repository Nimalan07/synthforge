import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models import UtilityEvaluationRun
from app.schemas.utility import UtilityEvaluationRequest, UtilityEvaluationRunRead
from app.services.utility_service import (
    _serialize_utility,
    get_utility_run,
    list_utility_runs_for_synthesis,
    run_utility_evaluation,
)

router = APIRouter(tags=["Utility Evaluation"])


@router.post(
    "/synthesis-runs/{run_id}/evaluate-utility",
    response_model=UtilityEvaluationRunRead,
    status_code=201,
)
def evaluate_synthesis_utility(
    run_id: uuid.UUID,
    payload: UtilityEvaluationRequest,
    db: Session = Depends(get_db),
):
    return run_utility_evaluation(run_id, payload, db)


@router.get("/utility-runs", response_model=list[UtilityEvaluationRunRead])
def list_all_utility_runs(
    limit: int = 50,
    db: Session = Depends(get_db),
):
    runs = db.scalars(
        select(UtilityEvaluationRun)
        .order_by(UtilityEvaluationRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_serialize_utility(r) for r in runs]


@router.get("/utility-runs/{utility_id}", response_model=UtilityEvaluationRunRead)
def get_utility_run_detail(
    utility_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return get_utility_run(utility_id, db)


@router.get(
    "/synthesis-runs/{run_id}/utility-evaluations",
    response_model=list[UtilityEvaluationRunRead],
)
def list_synthesis_utility_evaluations(
    run_id: uuid.UUID,
    db: Session = Depends(get_db),
):
    return list_utility_runs_for_synthesis(run_id, db)
