import uuid
from typing import Iterable

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import READ_ROLES
from app.models import (
    BackgroundJob,
    DPSynthesisRun,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Organization,
    OrganizationMember,
    PreprocessingRun,
    PrivacyEvaluationRun,
    ProfilingRun,
    Project,
    SynthesisRun,
    User,
    UtilityEvaluationRun,
)


def get_user_organization_ids(db: Session, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        db.scalars(
            select(OrganizationMember.organization_id).where(
                OrganizationMember.user_id == user_id
            )
        ).all()
    )


def verify_org_membership(
    db: Session,
    user: User,
    organization_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> OrganizationMember:
    org = db.get(Organization, organization_id)
    if org is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Organization not found",
        )

    membership = db.scalar(
        select(OrganizationMember).where(
            OrganizationMember.organization_id == organization_id,
            OrganizationMember.user_id == user.id,
        )
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User is not a member of this organization",
        )
    if membership.role not in set(allowed_roles):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Insufficient organization permissions",
        )
    return membership


def authorize_project(
    db: Session,
    user: User,
    project_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    verify_org_membership(db, user, project.organization_id, allowed_roles)
    return project


def authorize_dataset(
    db: Session,
    user: User,
    dataset_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> tuple[Dataset, Project]:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    project = authorize_project(db, user, dataset.project_id, allowed_roles)
    return dataset, project


def authorize_dataset_version(
    db: Session,
    user: User,
    dataset_id: uuid.UUID,
    version_number: int,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> tuple[DatasetVersion, Dataset, Project]:
    dataset, project = authorize_dataset(db, user, dataset_id, allowed_roles)
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return version, dataset, project


def _authorize_version_id(
    db: Session,
    user: User,
    dataset_version_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> Project:
    version = db.get(DatasetVersion, dataset_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    _, project = authorize_dataset(db, user, version.dataset_id, allowed_roles)
    return project


def authorize_profiling_run(
    db: Session,
    user: User,
    profiling_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> ProfilingRun:
    run = db.get(ProfilingRun, profiling_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Profiling run not found")
    _authorize_version_id(db, user, run.dataset_version_id, allowed_roles)
    return run


def authorize_preprocessing_run(
    db: Session,
    user: User,
    run_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> PreprocessingRun:
    run = db.get(PreprocessingRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Preprocessing run not found")
    _authorize_version_id(db, user, run.dataset_version_id, allowed_roles)
    return run


def authorize_synthesis_run(
    db: Session,
    user: User,
    synthesis_run_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> SynthesisRun:
    run = db.get(SynthesisRun, synthesis_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Synthesis run not found")
    _authorize_version_id(db, user, run.dataset_version_id, allowed_roles)
    return run


def authorize_dp_run(
    db: Session,
    user: User,
    dp_run_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> DPSynthesisRun:
    run = db.get(DPSynthesisRun, dp_run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="DP synthesis run not found")
    _authorize_version_id(db, user, run.dataset_version_id, allowed_roles)
    return run


def authorize_evaluation_run(
    db: Session,
    user: User,
    evaluation_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> EvaluationRun:
    run = db.get(EvaluationRun, evaluation_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Evaluation run not found")
    authorize_synthesis_run(db, user, run.synthesis_run_id, allowed_roles)
    return run


def authorize_utility_run(
    db: Session,
    user: User,
    utility_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> UtilityEvaluationRun:
    run = db.get(UtilityEvaluationRun, utility_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Utility evaluation run not found")
    authorize_synthesis_run(db, user, run.synthesis_run_id, allowed_roles)
    return run


def authorize_privacy_run(
    db: Session,
    user: User,
    privacy_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> PrivacyEvaluationRun:
    run = db.get(PrivacyEvaluationRun, privacy_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Privacy evaluation run not found")
    authorize_synthesis_run(db, user, run.synthesis_run_id, allowed_roles)
    return run


def authorize_background_job(
    db: Session,
    user: User,
    job_id: uuid.UUID,
    allowed_roles: Iterable[str] = READ_ROLES,
) -> BackgroundJob:
    job = db.get(BackgroundJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Background job not found")
    authorize_dataset(db, user, job.dataset_id, allowed_roles)
    return job
