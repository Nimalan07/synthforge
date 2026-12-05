from mlflow.tracking import MlflowClient

from app.core.config import settings
from app.services.mlflow_tracking import (
    DPTrackingPayload,
    SynthesisTrackingPayload,
    log_dp_synthesis_run,
    log_evaluation_metrics,
    log_synthesis_run,
)


def test_mlflow_logs_standard_dp_and_failed_runs(tmp_path, monkeypatch):
    tracking_uri = f"sqlite:///{(tmp_path / 'mlflow_test.db').as_posix()}"
    monkeypatch.setattr(settings, "MLFLOW_TRACKING_URI", tracking_uri)
    monkeypatch.setattr(settings, "MLFLOW_EXPERIMENT_NAME", "synthforge_test")

    client = MlflowClient(tracking_uri=tracking_uri)

    # 1. Standard generator run + attached evaluation metrics
    syn_run_id = log_synthesis_run(
        SynthesisTrackingPayload(
            synthesis_run_id="11111111-1111-1111-1111-111111111111",
            dataset_id="22222222-2222-2222-2222-222222222222",
            dataset_version=1,
            algorithm="ctgan",
            requested_rows=100,
            generated_rows=100,
            duration_seconds=1.25,
            status="succeeded",
            configuration={
                "random_seed": 42,
                "output_format": "parquet",
                "parameters": {"epochs": 10, "batch_size": 20},
            },
        )
    )
    assert syn_run_id is not None

    log_evaluation_metrics(
        syn_run_id,
        {
            "fidelity_score": 88.5,
            "utility_score": 82.0,
            "mia_roc_auc": 0.54,
            "skipped_none_metric": None,
        },
    )

    syn_data = client.get_run(syn_run_id)
    assert syn_data.info.status == "FINISHED"
    assert syn_data.data.tags["is_differentially_private"] == "false"
    assert syn_data.data.params["algorithm"] == "ctgan"
    assert syn_data.data.params["param.epochs"] == "10"
    assert syn_data.data.metrics["fidelity_score"] == 88.5
    assert syn_data.data.metrics["utility_score"] == 82.0
    assert syn_data.data.metrics["mia_roc_auc"] == 0.54
    assert "skipped_none_metric" not in syn_data.data.metrics

    # 2. DP-VAE experimental run
    dp_run_id = log_dp_synthesis_run(
        DPTrackingPayload(
            dp_run_id="33333333-3333-3333-3333-333333333333",
            dataset_id="22222222-2222-2222-2222-222222222222",
            dataset_version=1,
            requested_rows=50,
            generated_rows=50,
            duration_seconds=2.5,
            status="succeeded",
            dp_status="experimental",
            requested_epsilon=5.0,
            achieved_epsilon=4.85,
            delta=1e-5,
            noise_multiplier=1.12,
            max_grad_norm=1.0,
            sample_rate=0.25,
            training_steps=12,
            accountant_type="rdp",
            secure_rng=False,
        )
    )
    assert dp_run_id is not None
    dp_data = client.get_run(dp_run_id)
    assert dp_data.info.status == "FINISHED"
    assert dp_data.data.tags["privacy_mechanism"] == "dp_sgd"
    assert dp_data.data.tags["is_differentially_private"] == "false"
    assert dp_data.data.tags["dp_status"] == "experimental"
    assert dp_data.data.tags["privacy_unit"] == "one_record"
    assert dp_data.data.tags["adjacency"] == "add_remove_one"
    assert dp_data.data.metrics["achieved_epsilon"] == 4.85
    assert dp_data.data.metrics["training_steps"] == 12.0

    # 3. Failed run
    failed_id = log_synthesis_run(
        SynthesisTrackingPayload(
            synthesis_run_id="44444444-4444-4444-4444-444444444444",
            dataset_id="22222222-2222-2222-2222-222222222222",
            dataset_version=1,
            algorithm="gaussian_copula",
            requested_rows=10,
            generated_rows=None,
            duration_seconds=0.1,
            status="failed",
            configuration={},
            error_message="No synthesizable columns",
        )
    )
    assert failed_id is not None
    failed_data = client.get_run(failed_id)
    assert failed_data.info.status == "FAILED"
    assert "No synthesizable columns" in failed_data.data.tags["error_message"]
