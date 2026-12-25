import tempfile
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fastapi import HTTPException
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

if TYPE_CHECKING:
    from synthforge_engine.differential_privacy import DPConfig

from app.models import BackgroundJob, DPSynthesisRun, DatasetVersion
from app.schemas.dp_synthesis import (
    DPDatasetVersionBudgetRead,
    DPSynthesisRequestPayload,
)
from app.services.mlflow_tracking import (
    DPTrackingPayload,
    log_dp_synthesis_run,
)
from app.storage import (
    ConfiguredStorageProxy,
    open_storage_path,
    safe_delete_storage,
    storage_exists,
)

storage = ConfiguredStorageProxy()


def _default_run_dp_synthesis_file(*args: Any, **kwargs: Any) -> dict[str, Any]:
    from synthforge_engine.differential_privacy import (
        run_dp_synthesis_file as _impl,
    )

    return _impl(*args, **kwargs)


run_dp_synthesis_file: Any = _default_run_dp_synthesis_file


class DPExecutionAlreadyOwnedError(RuntimeError):
    """Raised when another worker already holds the PostgreSQL execution lock for a DPSynthesisRun."""


def _dp_run_lock_key(run_id: uuid.UUID) -> int:
    return int.from_bytes(run_id.bytes[:8], "big", signed=True)


@contextmanager
def _acquire_dp_run_execution_lock(run_id: uuid.UUID, db: Session):
    """Acquire a non-transactional PostgreSQL session-level advisory lock for a DPSynthesisRun."""
    bind = db.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        yield True
        return

    lock_key = _dp_run_lock_key(run_id)
    conn = bind.connect().execution_options(isolation_level="AUTOCOMMIT")
    acquired = False
    try:
        acquired = bool(
            conn.execute(
                text("SELECT pg_try_advisory_lock(:k)"), {"k": lock_key}
            ).scalar()
        )
        yield acquired
    finally:
        if acquired:
            try:
                conn.execute(text("SELECT pg_advisory_unlock(:k)"), {"k": lock_key})
            except Exception:
                pass
        conn.close()


def _is_released_run(run: DPSynthesisRun) -> bool:
    """Return True if the run produced/released a private-data-dependent artifact."""
    return run.status == "succeeded" or (
        run.status == "failed" and run.artifact_key is not None
    )


def _is_pending_reservation(run: DPSynthesisRun) -> bool:
    """Return True if the run currently holds an active privacy budget reservation."""
    return run.status in {"pending", "running"}


def compute_dataset_version_dp_budget(
    dataset_id: uuid.UUID,
    version: DatasetVersion,
    db: Session,
) -> DPDatasetVersionBudgetRead:
    """Compute cumulative DP budget and compatibility status for a DatasetVersion."""
    runs = db.scalars(
        select(DPSynthesisRun)
        .where(DPSynthesisRun.dataset_version_id == version.id)
        .order_by(DPSynthesisRun.created_at.asc())
    ).all()

    released_runs = [r for r in runs if _is_released_run(r)]
    pending_runs = [r for r in runs if _is_pending_reservation(r)]
    reserved_epsilon = round(sum(float(r.requested_epsilon) for r in pending_runs), 6)

    assumptions: list[str] = [
        "Only runs with released private-data-dependent artifacts are composed; failed runs without released artifacts are excluded.",
    ]
    warnings: list[str] = []

    if pending_runs:
        warnings.append(
            f"{len(pending_runs)} active DP synthesis reservation(s) totaling {reserved_epsilon} requested epsilon are in progress."
        )
        if reserved_epsilon > 10.0:
            warnings.append(
                "High pending privacy reservation (epsilon > 10): larger epsilon values generally provide weaker privacy protection."
            )

    if not released_runs:
        assumptions.append("No released DP synthesis runs exist for this dataset version.")
        return DPDatasetVersionBudgetRead(
            dataset_id=dataset_id,
            dataset_version_id=version.id,
            version_number=version.version_number,
            successful_releases=0,
            pending_reservations=len(pending_runs),
            reserved_epsilon=reserved_epsilon,
            cumulative_epsilon=0.0,
            cumulative_delta=None,
            composition_method="none",
            accountant_compatible=True,
            reliable=True,
            assumptions=assumptions,
            warnings=warnings,
        )

    epsilons: list[float] = []
    deltas: list[float] = []
    adjacencies: set[str] = set()
    accountant_types: set[str] = set()
    opacus_versions: set[str] = set()
    replay_steps: list[tuple[float, float, int]] = []
    missing_for_basic = False
    missing_for_replay = False
    incompatible_sampling = False
    has_failed_with_artifact = False
    has_experimental = False

    for run in released_runs:
        if run.status == "failed" and run.artifact_key is not None:
            has_failed_with_artifact = True
        if run.dp_status == "experimental":
            has_experimental = True

        meta = run.accountant_metadata or {}
        eps = run.achieved_epsilon if run.achieved_epsilon is not None else meta.get("epsilon")
        delta = run.delta if run.delta is not None else meta.get("delta")
        adjacency = meta.get("adjacency")
        acct_type = meta.get("accountant_type")
        noise_mult = (
            run.noise_multiplier
            if run.noise_multiplier is not None
            else meta.get("noise_multiplier")
        )
        sample_rate = meta.get("sample_rate")
        steps = (
            run.training_steps
            if run.training_steps is not None
            else meta.get("training_steps")
        )
        acct_cfg = meta.get("accountant_config") or {}
        sampling_mech = acct_cfg.get("sampling", "poisson")
        if acct_cfg.get("opacus_version"):
            opacus_versions.add(str(acct_cfg["opacus_version"]))

        if eps is None or delta is None or not (0.0 < float(delta) < 1.0) or not adjacency:
            missing_for_basic = True
        else:
            epsilons.append(float(eps))
            deltas.append(float(delta))
            adjacencies.add(str(adjacency))

        if acct_type:
            accountant_types.add(str(acct_type))
        else:
            missing_for_replay = True

        if sampling_mech != "poisson":
            incompatible_sampling = True

        if (
            noise_mult is None
            or float(noise_mult) <= 0.0
            or sample_rate is None
            or not (0.0 < float(sample_rate) <= 1.0)
            or steps is None
            or int(steps) <= 0
        ):
            missing_for_replay = True
        else:
            replay_steps.append((float(noise_mult), float(sample_rate), int(steps)))

    if has_failed_with_artifact:
        warnings.append(
            "One or more failed runs already had a released artifact and are included in cumulative privacy expenditure."
        )
    if has_experimental:
        warnings.append(
            "Includes experimental DP-VAE runs (non-CSPRNG noise); cumulative epsilon is not a production DP certification."
        )

    if missing_for_basic or len(adjacencies) != 1:
        warnings.append(
            "Cumulative privacy composition is unavailable: released runs have missing epsilon/delta/adjacency metadata or conflicting adjacency definitions."
        )
        return DPDatasetVersionBudgetRead(
            dataset_id=dataset_id,
            dataset_version_id=version.id,
            version_number=version.version_number,
            successful_releases=len(released_runs),
            pending_reservations=len(pending_runs),
            reserved_epsilon=reserved_epsilon,
            cumulative_epsilon=None,
            cumulative_delta=None,
            composition_method="unavailable",
            accountant_compatible=False,
            reliable=False,
            assumptions=assumptions,
            warnings=warnings,
        )

    ref_adjacency = next(iter(adjacencies))
    ref_delta = deltas[0]
    deltas_match = all(abs(d - ref_delta) <= 1e-12 for d in deltas)

    if (
        not missing_for_replay
        and not incompatible_sampling
        and len(opacus_versions) <= 1
        and accountant_types == {"rdp"}
        and ref_adjacency == "add_remove_one"
        and deltas_match
    ):
        from opacus.accountants import RDPAccountant

        try:
            rdp = RDPAccountant()
            for noise_mult, sample_rate, steps in replay_steps:
                rdp.history.append((noise_mult, sample_rate, steps))
            cumulative_eps = float(rdp.get_epsilon(delta=ref_delta))
            if cumulative_eps > 10.0:
                warnings.append(
                    "High cumulative privacy expenditure (epsilon > 10): larger epsilon values generally provide weaker privacy protection."
                )
            assumptions.extend(
                [
                    "Composed using Opacus RDPAccountant replay over (noise_multiplier, sample_rate, training_steps) under Poisson subsampling.",
                    f"Consistent adjacency assumption: {ref_adjacency}; identical target delta={ref_delta}.",
                ]
            )
            return DPDatasetVersionBudgetRead(
                dataset_id=dataset_id,
                dataset_version_id=version.id,
                version_number=version.version_number,
                successful_releases=len(released_runs),
                pending_reservations=len(pending_runs),
                reserved_epsilon=reserved_epsilon,
                cumulative_epsilon=round(cumulative_eps, 6),
                cumulative_delta=ref_delta,
                composition_method="opacus_rdp_replay",
                accountant_compatible=True,
                reliable=True,
                assumptions=assumptions,
                warnings=warnings,
            )
        except Exception as exc:
            warnings.append(f"RDP accountant replay failed ({exc}); falling back to sequential composition.")

    # Incompatible or incomplete accountant parameters (but same adjacency & valid eps/delta)
    sum_delta = sum(deltas)
    if sum_delta >= 1.0:
        warnings.append(
            "Cumulative privacy composition is unavailable: conservative sequential delta sum >= 1.0."
        )
        return DPDatasetVersionBudgetRead(
            dataset_id=dataset_id,
            dataset_version_id=version.id,
            version_number=version.version_number,
            successful_releases=len(released_runs),
            pending_reservations=len(pending_runs),
            reserved_epsilon=reserved_epsilon,
            cumulative_epsilon=None,
            cumulative_delta=None,
            composition_method="unavailable",
            accountant_compatible=False,
            reliable=False,
            assumptions=assumptions,
            warnings=warnings,
        )

    warnings.append(
        "Accountant types, delta values, sampling assumptions, or replay parameters are incompatible or incomplete; returning conservative sequential basic composition upper bound (sum of epsilons and deltas)."
    )
    assumptions.append(
        f"Conservative sequential composition fallback (sum of achieved_epsilon and delta) under consistent adjacency={ref_adjacency}."
    )
    seq_eps = round(sum(epsilons), 6)
    if seq_eps > 10.0:
        warnings.append(
            "High cumulative privacy expenditure (epsilon > 10): larger epsilon values generally provide weaker privacy protection."
        )
    return DPDatasetVersionBudgetRead(
        dataset_id=dataset_id,
        dataset_version_id=version.id,
        version_number=version.version_number,
        successful_releases=len(released_runs),
        pending_reservations=len(pending_runs),
        reserved_epsilon=reserved_epsilon,
        cumulative_epsilon=seq_eps,
        cumulative_delta=sum_delta if not deltas_match else ref_delta,
        composition_method="sequential_basic_fallback",
        accountant_compatible=False,
        reliable=False,
        assumptions=assumptions,
        warnings=warnings,
    )


def get_dataset_version_dp_budget(
    dataset_id: uuid.UUID,
    version_number: int,
    db: Session,
) -> DPDatasetVersionBudgetRead:
    version = db.scalar(
        select(DatasetVersion).where(
            DatasetVersion.dataset_id == dataset_id,
            DatasetVersion.version_number == version_number,
        )
    )
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")
    return compute_dataset_version_dp_budget(dataset_id, version, db)


def _build_dp_config(payload: DPSynthesisRequestPayload) -> "DPConfig":
    from synthforge_engine.differential_privacy import DPConfig

    try:
        return DPConfig(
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
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _find_existing_dp_artifact_key(
    run_id: uuid.UUID,
    explicit_key: str | None,
    output_format: str = "parquet",
) -> tuple[str | None, bool]:
    """Check DB key and local storage for an existing artifact. Returns (key, is_ambiguous)."""
    if explicit_key is not None:
        return explicit_key, False
    candidate_keys = list(
        dict.fromkeys(
            (
                f"dp_synthetic/{run_id}/dp_synthetic_data.{output_format}",
                f"dp_synthetic/{run_id}/dp_synthetic_data.parquet",
                f"dp_synthetic/{run_id}/dp_synthetic_data.csv",
            )
        )
    )
    for key in candidate_keys:
        try:
            if storage_exists(storage, key):
                return key, False
        except Exception:
            return None, True
    return None, False


def release_dp_reservation_safely(
    run_id: uuid.UUID,
    error_message: str,
    db: Session,
) -> DPSynthesisRun | None:
    """Safely release a pre-artifact DP reservation, or preserve it if an artifact exists or state is ambiguous."""
    run = db.get(DPSynthesisRun, run_id)
    if run is None or run.status == "succeeded":
        return run

    cfg_fmt = str((run.configuration or {}).get("output_format") or "parquet")
    found_key, ambiguous = _find_existing_dp_artifact_key(
        run.id, run.artifact_key, cfg_fmt
    )
    if ambiguous:
        return run

    now = datetime.now(timezone.utc)
    if found_key is not None:
        run.status = "failed"
        run.artifact_key = found_key
        run.error_message = error_message[:500]
        run.completed_at = now
        db.commit()
        db.refresh(run)
        return run

    run.status = "failed"
    run.dp_status = "failed"
    run.artifact_key = None
    run.error_message = error_message[:500]
    run.completed_at = now
    db.commit()
    db.refresh(run)
    return run


def reserve_dp_synthesis_run(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    db: Session,
    idempotency_key: str | None = None,
) -> tuple[DPSynthesisRun, bool]:
    """Validate DP config and transactionally reserve privacy budget on DatasetVersion."""
    effective_idempotency_key = payload.idempotency_key or idempotency_key
    if (
        payload.idempotency_key
        and idempotency_key
        and payload.idempotency_key != idempotency_key
    ):
        raise HTTPException(
            status_code=422,
            detail="Conflicting idempotency_key between request body and Idempotency-Key header",
        )

    cfg = _build_dp_config(payload)

    version_stmt = select(DatasetVersion).where(
        DatasetVersion.dataset_id == dataset_id,
        DatasetVersion.version_number == version_number,
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        version_stmt = version_stmt.with_for_update()

    version = db.scalar(version_stmt)
    if version is None:
        db.rollback()
        raise HTTPException(status_code=404, detail="Dataset version not found")

    if effective_idempotency_key:
        existing = db.scalar(
            select(DPSynthesisRun).where(
                DPSynthesisRun.dataset_version_id == version.id,
                DPSynthesisRun.idempotency_key == effective_idempotency_key,
            )
        )
        if existing is not None:
            db.rollback()
            return existing, True

    if not storage_exists(storage, version.storage_key):
        db.rollback()
        raise HTTPException(
            status_code=404,
            detail="Stored dataset file not found",
        )

    if payload.max_cumulative_epsilon is not None:
        budget = compute_dataset_version_dp_budget(dataset_id, version, db)
        if budget.cumulative_epsilon is None:
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail="Cannot enforce max_cumulative_epsilon: cumulative privacy composition is unavailable due to incomplete or incompatible historical metadata",
            )
        projected_epsilon = (
            float(budget.cumulative_epsilon)
            + float(budget.reserved_epsilon)
            + float(cfg.target_epsilon)
        )
        if projected_epsilon > float(payload.max_cumulative_epsilon):
            db.rollback()
            raise HTTPException(
                status_code=422,
                detail=(
                    f"Cumulative privacy budget cap exceeded: projected epsilon {projected_epsilon:.6f} "
                    f"(released={budget.cumulative_epsilon}, reserved={budget.reserved_epsilon}, "
                    f"requested={cfg.target_epsilon}) exceeds max_cumulative_epsilon={payload.max_cumulative_epsilon}"
                ),
            )

    run = DPSynthesisRun(
        dataset_version_id=version.id,
        algorithm="dp_vae",
        status="running",
        dp_status="experimental",
        configuration=payload.model_dump(),
        requested_epsilon=cfg.target_epsilon,
        delta=cfg.delta,
        max_grad_norm=cfg.max_grad_norm,
        requested_rows=payload.num_rows,
        idempotency_key=effective_idempotency_key,
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run, False


def execute_reserved_dp_synthesis_run(
    run_id: uuid.UUID,
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    db: Session,
    *,
    release_on_failure: bool = True,
    progress_callback=None,
) -> DPSynthesisRun:
    """Execute training and artifact release for an already-reserved DPSynthesisRun."""
    with _acquire_dp_run_execution_lock(run_id, db) as lock_acquired:
        if not lock_acquired:
            raise DPExecutionAlreadyOwnedError(
                f"DPSynthesisRun {run_id} is already actively owned by another worker"
            )
        return _execute_reserved_dp_synthesis_run_locked(
            run_id=run_id,
            dataset_id=dataset_id,
            version_number=version_number,
            payload=payload,
            db=db,
            release_on_failure=release_on_failure,
            progress_callback=progress_callback,
        )


def _execute_reserved_dp_synthesis_run_locked(
    run_id: uuid.UUID,
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    db: Session,
    *,
    release_on_failure: bool = True,
    progress_callback=None,
) -> DPSynthesisRun:
    """Locked inner implementation of execute_reserved_dp_synthesis_run."""
    run = db.get(DPSynthesisRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Reserved DP synthesis run not found")

    if run.status == "succeeded":
        return run

    cfg = _build_dp_config(payload)
    found_key, ambiguous = _find_existing_dp_artifact_key(
        run.id, run.artifact_key, cfg.output_format
    )
    if ambiguous:
        raise RuntimeError("Storage state is ambiguous for reserved DP synthesis run")
    if found_key is not None:
        if run.artifact_key is None:
            run.artifact_key = found_key
            db.commit()
            db.refresh(run)
        if run.status == "failed":
            raise HTTPException(
                status_code=422,
                detail="DP synthesis run already failed after artifact release; refusing to retrain",
            )
        return run

    version = db.get(DatasetVersion, run.dataset_version_id)
    if version is None:
        raise HTTPException(status_code=404, detail="Dataset version not found")

    if not storage_exists(storage, version.storage_key):
        raise HTTPException(status_code=404, detail="Stored dataset file not found")

    artifact_key = f"dp_synthetic/{run.id}/dp_synthetic_data.{cfg.output_format}"
    temp = tempfile.NamedTemporaryFile(suffix=f".{cfg.output_format}", delete=False)
    temp_path = Path(temp.name)
    temp.close()
    artifact_saved = False
    saved_acct: dict | None = None

    try:
        if progress_callback is not None:
            progress_callback(25, "training")

        import opacus

        with open_storage_path(storage, version.storage_key) as input_path:
            meta = run_dp_synthesis_file(
                input_path=input_path,
                output_path=temp_path,
                config=cfg,
                input_format=version.file_format,
            )
        acct = dict(meta["accountant"])
        actual_eps = float(acct["epsilon"])
        if actual_eps > float(run.requested_epsilon) + 1e-6 or (
            payload.max_cumulative_epsilon is not None
            and actual_eps > float(run.requested_epsilon)
        ):
            raise ValueError(
                f"Achieved epsilon {actual_eps} exceeded reserved budget {run.requested_epsilon}"
            )

        acct["accountant_config"] = {
            "opacus_version": getattr(opacus, "__version__", "unknown"),
            "accountant_type": acct.get("accountant_type", "rdp"),
            "sampling": "poisson",
            "secure_rng": bool(acct.get("secure_rng", False)),
        }
        if progress_callback is not None:
            progress_callback(90, "saving_artifact")

        storage.save(temp_path, artifact_key)
        artifact_saved = True
        saved_acct = acct

        if progress_callback is not None:
            progress_callback(95, "finalizing")
        completed_at = datetime.now(timezone.utc)
        duration = (completed_at - run.started_at).total_seconds() if run.started_at else 0.0
        mlflow_run_id = log_dp_synthesis_run(
            DPTrackingPayload(
                dp_run_id=str(run.id),
                dataset_id=str(dataset_id),
                dataset_version=version_number,
                requested_rows=payload.num_rows,
                generated_rows=meta["rows_generated"],
                duration_seconds=duration,
                status="succeeded",
                dp_status=meta["dp_status"],
                requested_epsilon=cfg.target_epsilon,
                achieved_epsilon=acct["epsilon"],
                delta=cfg.delta,
                noise_multiplier=acct["noise_multiplier"],
                max_grad_norm=cfg.max_grad_norm,
                sample_rate=acct["sample_rate"],
                training_steps=acct["training_steps"],
                accountant_type=acct["accountant_type"],
                secure_rng=acct["secure_rng"],
            )
        )
        if mlflow_run_id:
            acct["mlflow_run_id"] = mlflow_run_id

        run.status = "succeeded"
        run.dp_status = meta["dp_status"]
        run.achieved_epsilon = acct["epsilon"]
        run.noise_multiplier = acct["noise_multiplier"]
        run.training_steps = acct["training_steps"]
        run.generated_rows = meta["rows_generated"]
        run.artifact_key = artifact_key
        run.artifact_format = meta["artifact_format"]
        run.accountant_metadata = acct
        run.assumptions = meta["assumptions"]
        run.completed_at = completed_at

        db.commit()
        db.refresh(run)
        return run
    except Exception as exc:
        db.rollback()
        if not artifact_saved:
            safe_delete_storage(storage, artifact_key, context="dp_synthesis")
        if artifact_saved or release_on_failure:
            failed = db.get(DPSynthesisRun, run.id)
            if failed is not None:
                completed_at = datetime.now(timezone.utc)
                duration = (
                    (completed_at - failed.started_at).total_seconds()
                    if failed.started_at
                    else 0.0
                )
                try:
                    log_dp_synthesis_run(
                        DPTrackingPayload(
                            dp_run_id=str(failed.id),
                            dataset_id=str(dataset_id),
                            dataset_version=version_number,
                            requested_rows=payload.num_rows,
                            generated_rows=None,
                            duration_seconds=duration,
                            status="failed",
                            dp_status="failed",
                            requested_epsilon=cfg.target_epsilon,
                            achieved_epsilon=saved_acct["epsilon"] if saved_acct else None,
                            delta=cfg.delta,
                            noise_multiplier=saved_acct["noise_multiplier"] if saved_acct else None,
                            max_grad_norm=cfg.max_grad_norm,
                            sample_rate=saved_acct["sample_rate"] if saved_acct else None,
                            training_steps=saved_acct["training_steps"] if saved_acct else None,
                            accountant_type=saved_acct["accountant_type"] if saved_acct else None,
                            secure_rng=cfg.secure_mode,
                            error_message=str(exc),
                        )
                    )
                except Exception:
                    pass
                failed.status = "failed"
                failed.dp_status = "failed" if not artifact_saved else failed.dp_status
                failed.artifact_key = artifact_key if artifact_saved else None
                if saved_acct is not None:
                    failed.achieved_epsilon = saved_acct["epsilon"]
                    failed.noise_multiplier = saved_acct["noise_multiplier"]
                    failed.training_steps = saved_acct["training_steps"]
                    failed.accountant_metadata = saved_acct
                failed.error_message = str(exc)
                failed.completed_at = completed_at
                db.commit()
        if release_on_failure:
            raise HTTPException(
                status_code=422,
                detail=f"DP synthesis failed: {str(exc)}",
            )
        raise
    finally:
        temp_path.unlink(missing_ok=True)


def run_dp_synthesis_for_version(
    dataset_id: uuid.UUID,
    version_number: int,
    payload: DPSynthesisRequestPayload,
    db: Session,
    idempotency_key: str | None = None,
) -> DPSynthesisRun:
    run, is_existing = reserve_dp_synthesis_run(
        dataset_id=dataset_id,
        version_number=version_number,
        payload=payload,
        db=db,
        idempotency_key=idempotency_key,
    )
    if is_existing:
        return run
    return execute_reserved_dp_synthesis_run(
        run_id=run.id,
        dataset_id=dataset_id,
        version_number=version_number,
        payload=payload,
        db=db,
        release_on_failure=True,
    )


def get_dp_run(run_id: uuid.UUID, db: Session) -> DPSynthesisRun:
    run = db.get(DPSynthesisRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="DP synthesis run not found")
    return run


def get_dp_artifact_path(run_id: uuid.UUID, db: Session) -> tuple[Path, str]:
    run = get_dp_run(run_id, db)
    if run.status != "succeeded" or not run.artifact_key:
        raise HTTPException(
            status_code=404,
            detail="DP synthetic artifact not available",
        )
    if not storage_exists(storage, run.artifact_key):
        raise HTTPException(
            status_code=404,
            detail="Stored DP synthetic file not found",
        )
    path = storage.get_path(run.artifact_key)
    filename = f"dp_synthetic_{run.id}.{run.artifact_format or 'parquet'}"
    return path, filename


def recover_stale_dp_reservations(
    db: Session,
    stale_after_seconds: int = 1800,
    active_task_ids: set[str] | None = None,
) -> dict[str, int]:
    """Safely reconcile stale pending/running DPSynthesisRun reservations without losing released artifacts."""
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        acquired = db.scalar(text("SELECT pg_try_advisory_xact_lock(723402)"))
        if not acquired:
            return {
                "checked": 0,
                "skipped_active": 0,
                "ambiguous_skipped": 0,
                "preserved_with_artifact": 0,
                "released_reservations": 0,
            }

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(seconds=stale_after_seconds)
    started_or_created = func.coalesce(
        DPSynthesisRun.started_at, DPSynthesisRun.created_at
    )
    stmt = select(DPSynthesisRun).where(
        DPSynthesisRun.status.in_(["pending", "running"]),
        started_or_created < cutoff,
    )
    if db.bind is not None and db.bind.dialect.name == "postgresql":
        stmt = stmt.with_for_update(skip_locked=True)

    stale_runs = db.scalars(stmt).all()
    counts = {
        "checked": len(stale_runs),
        "skipped_active": 0,
        "ambiguous_skipped": 0,
        "preserved_with_artifact": 0,
        "released_reservations": 0,
    }

    for run in stale_runs:
        with _acquire_dp_run_execution_lock(run.id, db) as lock_acquired:
            if not lock_acquired:
                counts["skipped_active"] += 1
                continue

            linked_job = db.scalar(
                select(BackgroundJob).where(BackgroundJob.dp_synthesis_run_id == run.id)
            )
            if (
                active_task_ids is not None
                and linked_job is not None
                and linked_job.celery_task_id
                and linked_job.celery_task_id in active_task_ids
            ):
                counts["skipped_active"] += 1
                continue

            cfg_fmt = str((run.configuration or {}).get("output_format") or "parquet")
            candidate_keys = list(
                dict.fromkeys(
                    k
                    for k in (
                        run.artifact_key,
                        f"dp_synthetic/{run.id}/dp_synthetic_data.{cfg_fmt}",
                        f"dp_synthetic/{run.id}/dp_synthetic_data.parquet",
                        f"dp_synthetic/{run.id}/dp_synthetic_data.csv",
                    )
                    if k
                )
            )

            found_artifact_key: str | None = run.artifact_key
            ambiguous = False
            if found_artifact_key is None:
                for key in candidate_keys:
                    try:
                        if storage_exists(storage, key):
                            found_artifact_key = key
                            break
                    except Exception:
                        ambiguous = True
                        break

            if ambiguous:
                counts["ambiguous_skipped"] += 1
                continue

            if found_artifact_key is not None:
                # Artifact was already persisted: preserve expenditure & accountant metadata
                run.status = "failed"
                run.artifact_key = found_artifact_key
                run.error_message = (
                    "Recovered stale DP run with released artifact preserved"
                )
                run.completed_at = now
                counts["preserved_with_artifact"] += 1
                continue

            # Confirmed no artifact was released and task is not active -> release reservation
            run.status = "failed"
            run.dp_status = "failed"
            run.artifact_key = None
            run.error_message = (
                "Stale DP reservation released after worker interruption (no artifact released)"
            )
            run.completed_at = now
            counts["released_reservations"] += 1

    db.commit()
    return counts
