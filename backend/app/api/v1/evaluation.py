import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import (
    authorize_evaluation_run,
    authorize_synthesis_run,
    get_user_organization_ids,
)
from app.models import (
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Project,
    SynthesisRun,
    User,
)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, WRITE_ROLES)
    return run_evaluation_for_synthesis(run_id, db)


@router.get("/evaluation-runs", response_model=list[EvaluationRunRead])
def list_all_evaluation_runs(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return []
    runs = db.scalars(
        select(EvaluationRun)
        .join(SynthesisRun, EvaluationRun.synthesis_run_id == SynthesisRun.id)
        .join(DatasetVersion, SynthesisRun.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Project, Dataset.project_id == Project.id)
        .where(Project.organization_id.in_(org_ids))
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_evaluation_run(db, current_user, evaluation_id, READ_ROLES)
    return get_evaluation_run(evaluation_id, db)


@router.get(
    "/synthesis-runs/{run_id}/evaluations",
    response_model=list[EvaluationRunRead],
)
def list_synthesis_evaluations(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, READ_ROLES)
    return list_evaluations_for_synthesis(run_id, db)
