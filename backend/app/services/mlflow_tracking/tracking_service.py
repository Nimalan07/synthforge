import logging
from typing import Any

from app.core.config import settings
from app.services.mlflow_tracking.client import get_mlflow_client
from app.services.mlflow_tracking.schemas import (
    DPTrackingPayload,
    SynthesisTrackingPayload,
)

logger = logging.getLogger(__name__)


def _get_or_create_experiment_id(client: Any) -> str:
    exp = client.get_experiment_by_name(settings.MLFLOW_EXPERIMENT_NAME)
    if exp is not None:
        return exp.experiment_id
    return client.create_experiment(settings.MLFLOW_EXPERIMENT_NAME)


def _safe_param_value(val: Any) -> str:
    return str(val)[:250]


def log_synthesis_run(payload: SynthesisTrackingPayload) -> str | None:
    """Log a standard (non-DP) synthesis run to MLflow without touching raw data."""
    if settings.DEMO_MODE:
        return None
    try:
        client = get_mlflow_client()
        exp_id = _get_or_create_experiment_id(client)
        run = client.create_run(
            experiment_id=exp_id,
            run_name=f"{payload.algorithm}_v{payload.dataset_version}_{payload.synthesis_run_id[:8]}",
            tags={
                "algorithm": payload.algorithm,
                "status": payload.status,
                "is_differentially_private": "false",
                "dataset_id": payload.dataset_id,
                "dataset_version": str(payload.dataset_version),
                "synthesis_run_id": payload.synthesis_run_id,
            },
        )
        run_id = run.info.run_id

        params: dict[str, Any] = {
            "algorithm": payload.algorithm,
            "dataset_id": payload.dataset_id,
            "dataset_version": payload.dataset_version,
            "synthesis_run_id": payload.synthesis_run_id,
            "requested_rows": payload.requested_rows,
            "random_seed": payload.configuration.get("random_seed"),
            "output_format": payload.configuration.get("output_format"),
        }
        algo_params = payload.configuration.get("parameters") or {}
        if isinstance(algo_params, dict):
            for k, v in algo_params.items():
                params[f"param.{k}"] = v

        for k, v in params.items():
            if v is not None:
                client.log_param(run_id, k, _safe_param_value(v))

        client.log_metric(run_id, "generation_duration_seconds", round(payload.duration_seconds, 4))
        if payload.generated_rows is not None:
            client.log_metric(run_id, "generated_row_count", float(payload.generated_rows))

        if payload.error_message:
            client.set_tag(run_id, "error_message", payload.error_message[:250])

        terminal_status = "FINISHED" if payload.status == "succeeded" else "FAILED"
        client.set_terminated(run_id, status=terminal_status)
        return run_id
    except Exception as exc:
        logger.warning("MLflow synthesis tracking skipped: %s", exc)
        return None


def log_dp_synthesis_run(payload: DPTrackingPayload) -> str | None:
    """Log an experimental DP-VAE run with explicit privacy accounting metadata."""
    if settings.DEMO_MODE:
        return None
    try:
        client = get_mlflow_client()
        exp_id = _get_or_create_experiment_id(client)
        is_dp_verified = "true" if payload.dp_status == "dp_verified" else "false"
        run = client.create_run(
            experiment_id=exp_id,
            run_name=f"dp_vae_v{payload.dataset_version}_{payload.dp_run_id[:8]}",
            tags={
                "algorithm": "dp_vae",
                "privacy_mechanism": "dp_sgd",
                "is_differentially_private": is_dp_verified,
                "dp_status": payload.dp_status,
                "privacy_unit": payload.privacy_unit,
                "adjacency": payload.adjacency,
                "status": payload.status,
                "dataset_id": payload.dataset_id,
                "dataset_version": str(payload.dataset_version),
                "dp_run_id": payload.dp_run_id,
            },
        )
        run_id = run.info.run_id

        params: dict[str, Any] = {
            "algorithm": "dp_vae",
            "dataset_id": payload.dataset_id,
            "dataset_version": payload.dataset_version,
            "dp_run_id": payload.dp_run_id,
            "requested_rows": payload.requested_rows,
            "requested_epsilon": payload.requested_epsilon,
            "delta": payload.delta,
            "noise_multiplier": payload.noise_multiplier,
            "max_grad_norm": payload.max_grad_norm,
            "sample_rate": payload.sample_rate,
            "accountant_type": payload.accountant_type,
            "secure_rng": payload.secure_rng,
            "privacy_unit": payload.privacy_unit,
            "adjacency": payload.adjacency,
        }
        for k, v in params.items():
            if v is not None:
                client.log_param(run_id, k, _safe_param_value(v))

        client.log_metric(run_id, "generation_duration_seconds", round(payload.duration_seconds, 4))
        if payload.generated_rows is not None:
            client.log_metric(run_id, "generated_row_count", float(payload.generated_rows))
        if payload.achieved_epsilon is not None:
            client.log_metric(run_id, "achieved_epsilon", float(payload.achieved_epsilon))
        if payload.training_steps is not None:
            client.log_metric(run_id, "training_steps", float(payload.training_steps))

        if payload.error_message:
            client.set_tag(run_id, "error_message", payload.error_message[:250])

        terminal_status = "FINISHED" if payload.status == "succeeded" else "FAILED"
        client.set_terminated(run_id, status=terminal_status)
        return run_id
    except Exception as exc:
        logger.warning("MLflow DP tracking skipped: %s", exc)
        return None


def log_evaluation_metrics(
    mlflow_run_id: str | None,
    metrics: dict[str, float | None],
) -> None:
    """Attach computed fidelity, utility, or privacy metrics to an existing MLflow run."""
    if settings.DEMO_MODE or not mlflow_run_id:
        return
    try:
        client = get_mlflow_client()
        for key, value in metrics.items():
            if value is not None:
                client.log_metric(mlflow_run_id, key, float(value))
    except Exception as exc:
        logger.warning("MLflow evaluation metric logging skipped: %s", exc)
