import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from synthforge_engine.synthesis import SynthesisRequest, build_generator

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.metrics import JOB_FAILURES_TOTAL, JOBS_TOTAL
from app.core.tenant import (
    authorize_background_job,
    authorize_dataset,
    authorize_synthesis_run,
    get_user_organization_ids,
    verify_org_membership,
)
from app.models import (
    BackgroundJob,
    Dataset,
    DatasetVersion,
    Project,
    SynthesisRun,
    User,
)
from app.schemas.job import (
    EvaluationJobCreate,
    JobStatusResponse,
    JobSubmitResponse,
    SynthesisJobCreate,
)
from app.schemas.privacy import PrivacyEvaluationRequest
from app.schemas.synthesis import SynthesisRequestPayload
from app.schemas.utility import UtilityEvaluationRequest
from app.storage.local import LocalStorage
from app.workers.tasks.evaluation_tasks import run_evaluation_job
from app.workers.tasks.synthesis_tasks import run_synthesis_job

router = APIRouter(tags=["Jobs"])
storage = LocalStorage()


def _verify_dataset_ownership(
    db: Session,
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID | None,
) -> tuple[Dataset, uuid.UUID]:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise HTTPException(status_code=404, detail="Dataset not found")
    project = db.get(Project, dataset.project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    if organization_id is not None and project.organization_id != organization_id:
        raise HTTPException(
            status_code=403,
            detail="Dataset does not belong to the specified organization",
        )
    return dataset, project.organization_id


def _serialize_job(job: BackgroundJob) -> JobStatusResponse:
    return JobStatusResponse(
        job_id=job.id,
        celery_task_id=job.celery_task_id,
        job_type=job.job_type,
        evaluation_type=job.evaluation_type,
        status=job.status,
        progress=None,
        result=job.result_summary if job.status == "completed" else None,
        error_message=job.error_message,
        organization_id=job.organization_id,
        dataset_id=job.dataset_id,
        dataset_version_id=job.dataset_version_id,
        synthesis_run_id=job.synthesis_run_id,
        evaluation_run_id=job.evaluation_run_id,
        utility_evaluation_run_id=job.utility_evaluation_run_id,
        privacy_evaluation_run_id=job.privacy_evaluation_run_id,
        created_at=job.created_at,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


@router.post(
    "/jobs/synthesis",
    response_model=JobSubmitResponse,
    status_code=202,
)
def submit_synthesis_job(
    payload: SynthesisJobCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _, project = authorize_dataset(db, current_user, payload.dataset_id, WRITE_ROLES)
    if (
        payload.organization_id is not None
        and project.organization_id != payload.organization_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Dataset does not belong to the specified organization",
        )
    resolved_org_id = project.organization_id

    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == payload.dataset_id,
            DatasetVersion.version_number == payload.version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")

    if not storage.get_path(version.storage_key).is_file():
        raise HTTPException(status_code=404, detail="Stored dataset file not found")

    syn_payload = SynthesisRequestPayload(
        algorithm=payload.algorithm,
        num_rows=payload.num_rows,
        random_seed=payload.random_seed,
        parameters=payload.parameters,
        output_format=payload.output_format,
    )
    try:
        engine_request = SynthesisRequest(
            algorithm=syn_payload.algorithm,
            num_rows=syn_payload.num_rows,
            random_seed=syn_payload.random_seed,
            parameters=syn_payload.parameters,
            output_format=syn_payload.output_format,
        )
        build_generator(engine_request)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    job = BackgroundJob(
        job_type="synthesis",
        status="queued",
        organization_id=resolved_org_id,
        dataset_id=payload.dataset_id,
        dataset_version_id=version.id,
        configuration=syn_payload.model_dump(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        async_result = run_synthesis_job.delay(str(job.id))
        job.celery_task_id = async_result.id
        db.commit()
        db.refresh(job)
        JOBS_TOTAL.labels(
            job_type="synthesis", algorithm=syn_payload.algorithm, status="queued"
        ).inc()
    except Exception:
        job.status = "failed"
        job.error_message = "Failed to enqueue synthesis background job"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        JOB_FAILURES_TOTAL.labels(
            job_type="synthesis", algorithm=syn_payload.algorithm
        ).inc()
        raise HTTPException(
            status_code=503,
            detail="Failed to enqueue synthesis background job",
        )

    return JobSubmitResponse(
        job_id=job.id,
        celery_task_id=job.celery_task_id,
        job_type=job.job_type,
        status=job.status,
    )


@router.post(
    "/jobs/evaluation",
    response_model=JobSubmitResponse,
    status_code=202,
)
def submit_evaluation_job(
    payload: EvaluationJobCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    syn_run = authorize_synthesis_run(
        db, current_user, payload.synthesis_run_id, WRITE_ROLES
    )
    if syn_run.status != "succeeded" or not syn_run.artifact_key:
        raise HTTPException(
            status_code=422,
            detail="Cannot evaluate a synthesis run that did not succeed",
        )

    version = db.get(DatasetVersion, syn_run.dataset_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Source dataset version not found")

    _, project = authorize_dataset(db, current_user, version.dataset_id, WRITE_ROLES)
    if (
        payload.organization_id is not None
        and project.organization_id != payload.organization_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Dataset does not belong to the specified organization",
        )
    resolved_org_id = project.organization_id

    if (
        not storage.get_path(version.storage_key).is_file()
        or not storage.get_path(syn_run.artifact_key).is_file()
    ):
        raise HTTPException(
            status_code=404,
            detail="Dataset artifact file not found on storage",
        )

    config_dict: dict = {}
    try:
        if payload.evaluation_type == "utility":
            config_dict = UtilityEvaluationRequest(**payload.configuration).model_dump()
        elif payload.evaluation_type == "privacy":
            config_dict = PrivacyEvaluationRequest(**payload.configuration).model_dump()
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    job = BackgroundJob(
        job_type="evaluation",
        evaluation_type=payload.evaluation_type,
        status="queued",
        organization_id=resolved_org_id,
        dataset_id=version.dataset_id,
        dataset_version_id=version.id,
        synthesis_run_id=syn_run.id,
        configuration=config_dict,
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    try:
        async_result = run_evaluation_job.delay(str(job.id))
        job.celery_task_id = async_result.id
        db.commit()
        db.refresh(job)
        JOBS_TOTAL.labels(
            job_type="evaluation",
            algorithm=syn_run.algorithm or "unknown",
            status="queued",
        ).inc()
    except Exception:
        job.status = "failed"
        job.error_message = "Failed to enqueue evaluation background job"
        job.completed_at = datetime.now(timezone.utc)
        db.commit()
        JOB_FAILURES_TOTAL.labels(
            job_type="evaluation",
            algorithm=syn_run.algorithm or "unknown",
        ).inc()
        raise HTTPException(
            status_code=503,
            detail="Failed to enqueue evaluation background job",
        )

    return JobSubmitResponse(
        job_id=job.id,
        celery_task_id=job.celery_task_id,
        job_type=job.job_type,
        evaluation_type=job.evaluation_type,
        status=job.status,
    )


@router.get("/jobs", response_model=list[JobStatusResponse])
def list_jobs(
    job_type: str | None = Query(default=None),
    status: str | None = Query(default=None),
    dataset_id: uuid.UUID | None = Query(default=None),
    organization_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    org_ids = get_user_organization_ids(db, current_user.id)
    if not org_ids:
        return []

    stmt = select(BackgroundJob).where(BackgroundJob.organization_id.in_(org_ids))
    if job_type is not None:
        stmt = stmt.where(BackgroundJob.job_type == job_type)
    if status is not None:
        stmt = stmt.where(BackgroundJob.status == status)
    if dataset_id is not None:
        authorize_dataset(db, current_user, dataset_id, READ_ROLES)
        stmt = stmt.where(BackgroundJob.dataset_id == dataset_id)
    if organization_id is not None:
        verify_org_membership(db, current_user, organization_id, READ_ROLES)
        stmt = stmt.where(BackgroundJob.organization_id == organization_id)

    jobs = db.scalars(
        stmt.order_by(BackgroundJob.created_at.desc()).limit(limit)
    ).all()
    return [_serialize_job(j) for j in jobs]


@router.get("/jobs/{job_id}", response_model=JobStatusResponse)
def get_job_status(
    job_id: uuid.UUID,
    organization_id: uuid.UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    job = authorize_background_job(db, current_user, job_id, READ_ROLES)
    if organization_id is not None and job.organization_id != organization_id:
        raise HTTPException(
            status_code=403,
            detail="Background job does not belong to the specified organization",
        )
    return _serialize_job(job)
