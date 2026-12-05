import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import (
    authorize_synthesis_run,
    authorize_utility_run,
    get_user_organization_ids,
)
from app.models import (
    Dataset,
    DatasetVersion,
    Project,
    SynthesisRun,
    User,
    UtilityEvaluationRun,
)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, WRITE_ROLES)
    return run_utility_evaluation(run_id, payload, db)


@router.get("/utility-runs", response_model=list[UtilityEvaluationRunRead])
def list_all_utility_runs(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return []
    runs = db.scalars(
        select(UtilityEvaluationRun)
        .join(SynthesisRun, UtilityEvaluationRun.synthesis_run_id == SynthesisRun.id)
        .join(DatasetVersion, SynthesisRun.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Project, Dataset.project_id == Project.id)
        .where(Project.organization_id.in_(org_ids))
        .order_by(UtilityEvaluationRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_serialize_utility(r) for r in runs]


@router.get("/utility-runs/{utility_id}", response_model=UtilityEvaluationRunRead)
def get_utility_run_detail(
    utility_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_utility_run(db, current_user, utility_id, READ_ROLES)
    return get_utility_run(utility_id, db)


@router.get(
    "/synthesis-runs/{run_id}/utility-evaluations",
    response_model=list[UtilityEvaluationRunRead],
)
def list_synthesis_utility_evaluations(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, READ_ROLES)
    return list_utility_runs_for_synthesis(run_id, db)
