import uuid

from fastapi import APIRouter, Body, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.tenant import (
    authorize_privacy_run,
    authorize_synthesis_run,
    get_user_organization_ids,
)
from app.models import (
    Dataset,
    DatasetVersion,
    PrivacyEvaluationRun,
    Project,
    SynthesisRun,
    User,
)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, WRITE_ROLES)
    return run_privacy_evaluation(run_id, payload, db)


@router.get("/privacy-runs", response_model=list[PrivacyEvaluationRunRead])
def list_all_privacy_runs(
    limit: int = 50,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return []
    runs = db.scalars(
        select(PrivacyEvaluationRun)
        .join(SynthesisRun, PrivacyEvaluationRun.synthesis_run_id == SynthesisRun.id)
        .join(DatasetVersion, SynthesisRun.dataset_version_id == DatasetVersion.id)
        .join(Dataset, DatasetVersion.dataset_id == Dataset.id)
        .join(Project, Dataset.project_id == Project.id)
        .where(Project.organization_id.in_(org_ids))
        .order_by(PrivacyEvaluationRun.created_at.desc())
        .limit(limit)
    ).all()
    return [_serialize_privacy(r) for r in runs]


@router.get("/privacy-runs/{privacy_id}", response_model=PrivacyEvaluationRunRead)
def get_privacy_run_detail(
    privacy_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_privacy_run(db, current_user, privacy_id, READ_ROLES)
    return get_privacy_run(privacy_id, db)


@router.get(
    "/synthesis-runs/{run_id}/privacy-evaluations",
    response_model=list[PrivacyEvaluationRunRead],
)
def list_synthesis_privacy_evaluations(
    run_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    authorize_synthesis_run(db, current_user, run_id, READ_ROLES)
    return list_privacy_runs_for_synthesis(run_id, db)
