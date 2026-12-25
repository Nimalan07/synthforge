import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from synthforge_engine.synthesis import SynthesisRequest, build_generator

from app.core.auth import READ_ROLES, WRITE_ROLES, get_current_user
from app.core.database import get_db
from app.core.demo import ensure_feature_enabled_in_demo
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
from app.schemas.dp_synthesis import DPSynthesisRequestPayload
from app.schemas.job import (
    DPSynthesisJobCreate,
    EvaluationJobCreate,
    JobStatusResponse,
    JobSubmitResponse,
    SynthesisJobCreate,
)
from app.schemas.privacy import PrivacyEvaluationRequest
from app.schemas.synthesis import SynthesisRequestPayload
from app.schemas.utility import UtilityEvaluationRequest
from app.services.dp_synthesis_service import (
    release_dp_reservation_safely,
    reserve_dp_synthesis_run,
)
from app.storage import ConfiguredStorageProxy, storage_exists

router = APIRouter(tags=["Jobs"])
storage = ConfiguredStorageProxy()


def __getattr__(name: str):
    if name == "run_dp_synthesis_job":
        from app.workers.tasks.dp_tasks import run_dp_synthesis_job

        globals()[name] = run_dp_synthesis_job
        return run_dp_synthesis_job
    if name == "run_evaluation_job":
        from app.workers.tasks.evaluation_tasks import run_evaluation_job

        globals()[name] = run_evaluation_job
        return run_evaluation_job
    if name == "run_synthesis_job":
        from app.workers.tasks.synthesis_tasks import run_synthesis_job

        globals()[name] = run_synthesis_job
        return run_synthesis_job
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _resolve_task(name: str):
    task = globals().get(name)
    if task is not None:
        return task
    return __getattr__(name)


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
        progress=job.progress,
        current_stage=job.current_stage,
        retry_count=job.retry_count,
        idempotency_key=job.idempotency_key,
        result=job.result_summary if job.status == "completed" else None,
        error_message=job.error_message,
        user_id=job.user_id,
        organization_id=job.organization_id,
        project_id=job.project_id,
        dataset_id=job.dataset_id,
        dataset_version_id=job.dataset_version_id,
        synthesis_run_id=job.synthesis_run_id,
        dp_synthesis_run_id=job.dp_synthesis_run_id,
        evaluation_run_id=job.evaluation_run_id,
        utility_evaluation_run_id=job.utility_evaluation_run_id,
        privacy_evaluation_run_id=job.privacy_evaluation_run_id,
        created_at=job.created_at,
        started_at=job.started_at,
        last_heartbeat_at=job.last_heartbeat_at,
        completed_at=job.completed_at,
    )


def _normalize_idempotency_key(idempotency_key: str | None) -> str | None:
    if idempotency_key is None:
        return None
    cleaned = idempotency_key.strip()
    if not cleaned or len(cleaned) > 128:
        raise HTTPException(
            status_code=422,
            detail="Idempotency-Key must be between 1 and 128 characters",
        )
    return cleaned


def _to_submit_response(job: BackgroundJob) -> JobSubmitResponse:
    return JobSubmitResponse(
        job_id=job.id,
        celery_task_id=job.celery_task_id,
        job_type=job.job_type,
        evaluation_type=job.evaluation_type,
        dp_synthesis_run_id=job.dp_synthesis_run_id,
        status=job.status,
    )


@router.post(
    "/jobs/synthesis",
    response_model=JobSubmitResponse,
    status_code=202,
)
def submit_synthesis_job(
    payload: SynthesisJobCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("Background synthesis jobs")
    cleaned_key = _normalize_idempotency_key(idempotency_key)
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

    if not storage_exists(storage, version.storage_key):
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

    config_dict = syn_payload.model_dump()

    def _validate_existing_syn(existing: BackgroundJob) -> JobSubmitResponse:
        if (
            existing.dataset_id != payload.dataset_id
            or existing.dataset_version_id != version.id
            or (existing.configuration or {}) != config_dict
        ):
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key already used with a different request payload",
            )
        return _to_submit_response(existing)

    if cleaned_key is not None:
        existing = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.organization_id == resolved_org_id,
                BackgroundJob.job_type == "synthesis",
                BackgroundJob.idempotency_key == cleaned_key,
            )
        )
        if existing is not None:
            return _validate_existing_syn(existing)

    job = BackgroundJob(
        job_type="synthesis",
        status="queued",
        progress=0,
        current_stage="queued",
        retry_count=0,
        idempotency_key=cleaned_key,
        user_id=current_user.id,
        organization_id=resolved_org_id,
        project_id=project.id,
        dataset_id=payload.dataset_id,
        dataset_version_id=version.id,
        configuration=config_dict,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if cleaned_key is not None:
            existing = db.scalar(
                select(BackgroundJob).where(
                    BackgroundJob.organization_id == resolved_org_id,
                    BackgroundJob.job_type == "synthesis",
                    BackgroundJob.idempotency_key == cleaned_key,
                )
            )
            if existing is not None:
                return _validate_existing_syn(existing)
        raise
    db.refresh(job)

    try:
        use_gpu = syn_payload.algorithm in {"ctgan", "tvae"} and bool(
            (syn_payload.parameters or {}).get("enable_gpu", False)
        )
        synthesis_task = _resolve_task("run_synthesis_job")
        if use_gpu:
            async_result = synthesis_task.apply_async(
                args=[str(job.id)], queue="isolated_training"
            )
        else:
            async_result = synthesis_task.delay(str(job.id))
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

    return _to_submit_response(job)


@router.post(
    "/jobs/dp-synthesis",
    response_model=JobSubmitResponse,
    status_code=202,
)
def submit_dp_synthesis_job(
    payload: DPSynthesisJobCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("Background DP synthesis jobs")
    header_key = _normalize_idempotency_key(idempotency_key)
    body_key = _normalize_idempotency_key(payload.idempotency_key)
    if header_key and body_key and header_key != body_key:
        raise HTTPException(
            status_code=422,
            detail="Conflicting idempotency_key between request body and Idempotency-Key header",
        )
    cleaned_key = body_key or header_key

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

    dp_payload = DPSynthesisRequestPayload(
        num_rows=payload.num_rows,
        target_epsilon=payload.target_epsilon,
        delta=payload.delta,
        max_grad_norm=payload.max_grad_norm,
        epochs=payload.epochs,
        batch_size=payload.batch_size,
        learning_rate=payload.learning_rate,
        latent_dim=payload.latent_dim,
        random_seed=payload.random_seed,
        secure_mode=payload.secure_mode,
        numerical_bounds=payload.numerical_bounds,
        categorical_vocabularies=payload.categorical_vocabularies,
        exclude_identifiers=payload.exclude_identifiers,
        output_format=payload.output_format,
        max_cumulative_epsilon=payload.max_cumulative_epsilon,
        idempotency_key=cleaned_key,
    )
    config_dict = dp_payload.model_dump(mode="json")

    def _dispatch_dp_job(target_job: BackgroundJob) -> JobSubmitResponse:
        try:
            async_result = _resolve_task("run_dp_synthesis_job").delay(
                str(target_job.id)
            )
            target_job.celery_task_id = async_result.id
            target_job.current_stage = "queued"
            target_job.error_message = None
            db.commit()
            db.refresh(target_job)
            JOBS_TOTAL.labels(
                job_type="dp_synthesis", algorithm="dp_vae", status="queued"
            ).inc()
            return _to_submit_response(target_job)
        except Exception:
            # Ambiguous broker publication outcome (e.g. Redis accepted message before socket drop):
            # DO NOT release the DP reservation synchronously; retain durable outbox state.
            target_job.status = "queued"
            target_job.current_stage = "dispatch_pending"
            target_job.error_message = (
                "Broker dispatch unconfirmed; DP reservation retained pending recovery or idempotent retry"
            )
            db.commit()
            JOB_FAILURES_TOTAL.labels(
                job_type="dp_synthesis", algorithm="dp_vae"
            ).inc()
            raise HTTPException(
                status_code=503,
                detail="DP synthesis job saved with reserved budget, but broker dispatch was not confirmed",
            )

    def _validate_existing_dp_job(existing: BackgroundJob) -> JobSubmitResponse:
        if (
            existing.dataset_id != payload.dataset_id
            or (existing.configuration or {}) != config_dict
        ):
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key already used with a different request payload",
            )
        if existing.status == "queued" and existing.celery_task_id is None:
            return _dispatch_dp_job(existing)
        return _to_submit_response(existing)

    if cleaned_key is not None:
        existing_job = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.organization_id == resolved_org_id,
                BackgroundJob.job_type == "dp_synthesis",
                BackgroundJob.idempotency_key == cleaned_key,
            )
        )
        if existing_job is not None:
            return _validate_existing_dp_job(existing_job)

    # Transactionally reserve privacy budget on DatasetVersion BEFORE creating/enqueuing Celery task
    dp_run, is_existing_dp = reserve_dp_synthesis_run(
        dataset_id=payload.dataset_id,
        version_number=payload.version_number,
        payload=dp_payload,
        db=db,
        idempotency_key=cleaned_key,
    )

    if is_existing_dp and cleaned_key is not None:
        existing_job = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.dp_synthesis_run_id == dp_run.id,
            )
        )
        if existing_job is not None:
            return _validate_existing_dp_job(existing_job)

    job = BackgroundJob(
        job_type="dp_synthesis",
        status="queued",
        progress=0,
        current_stage="queued",
        retry_count=0,
        idempotency_key=cleaned_key,
        user_id=current_user.id,
        organization_id=resolved_org_id,
        project_id=project.id,
        dataset_id=payload.dataset_id,
        dataset_version_id=dp_run.dataset_version_id,
        dp_synthesis_run_id=dp_run.id,
        configuration=config_dict,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if cleaned_key is not None:
            existing_job = db.scalar(
                select(BackgroundJob).where(
                    BackgroundJob.organization_id == resolved_org_id,
                    BackgroundJob.job_type == "dp_synthesis",
                    BackgroundJob.idempotency_key == cleaned_key,
                )
            )
            if existing_job is not None:
                return _validate_existing_dp_job(existing_job)
        raise
    db.refresh(job)

    return _dispatch_dp_job(job)


@router.post(
    "/jobs/evaluation",
    response_model=JobSubmitResponse,
    status_code=202,
)
def submit_evaluation_job(
    payload: EvaluationJobCreate,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_feature_enabled_in_demo("Background evaluation jobs")
    cleaned_key = _normalize_idempotency_key(idempotency_key)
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
        not storage_exists(storage, version.storage_key)
        or not storage_exists(storage, syn_run.artifact_key)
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

    def _validate_existing_eval(existing: BackgroundJob) -> JobSubmitResponse:
        if (
            existing.synthesis_run_id != syn_run.id
            or existing.evaluation_type != payload.evaluation_type
            or (existing.configuration or {}) != config_dict
        ):
            raise HTTPException(
                status_code=409,
                detail="Idempotency-Key already used with a different request payload",
            )
        return _to_submit_response(existing)

    if cleaned_key is not None:
        existing = db.scalar(
            select(BackgroundJob).where(
                BackgroundJob.organization_id == resolved_org_id,
                BackgroundJob.job_type == "evaluation",
                BackgroundJob.idempotency_key == cleaned_key,
            )
        )
        if existing is not None:
            return _validate_existing_eval(existing)

    job = BackgroundJob(
        job_type="evaluation",
        evaluation_type=payload.evaluation_type,
        status="queued",
        progress=0,
        current_stage="queued",
        retry_count=0,
        idempotency_key=cleaned_key,
        user_id=current_user.id,
        organization_id=resolved_org_id,
        project_id=project.id,
        dataset_id=version.dataset_id,
        dataset_version_id=version.id,
        synthesis_run_id=syn_run.id,
        configuration=config_dict,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        if cleaned_key is not None:
            existing = db.scalar(
                select(BackgroundJob).where(
                    BackgroundJob.organization_id == resolved_org_id,
                    BackgroundJob.job_type == "evaluation",
                    BackgroundJob.idempotency_key == cleaned_key,
                )
            )
            if existing is not None:
                return _validate_existing_eval(existing)
        raise
    db.refresh(job)

    try:
        async_result = _resolve_task("run_evaluation_job").delay(str(job.id))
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
    ensure_feature_enabled_in_demo("Background job listing")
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
    ensure_feature_enabled_in_demo("Background job status")
    job = authorize_background_job(db, current_user, job_id, READ_ROLES)
    if organization_id is not None and job.organization_id != organization_id:
        raise HTTPException(
            status_code=403,
            detail="Background job does not belong to the specified organization",
        )
    return _serialize_job(job)
