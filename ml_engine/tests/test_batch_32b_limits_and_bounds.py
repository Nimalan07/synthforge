from pathlib import Path

import pandas as pd
import pytest

from synthforge_engine.differential_privacy.schemas import (
    MAX_DP_BATCH_SIZE,
    MAX_DP_EPOCHS,
    MAX_DP_EPSILON,
    MAX_DP_GRAD_NORM,
    MAX_DP_LATENT_DIM,
    MAX_DP_LEARNING_RATE,
    MIN_DP_EPSILON,
    DPConfig,
)
from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.synthesis.schemas import (
    MAX_BATCH_SIZE,
    MAX_CTGAN_EPOCHS,
    MAX_CTGAN_PAC,
    CTGANConfig,
    GaussianCopulaConfig,
    TVAEConfig,
)


def test_data003_loader_enforces_row_column_and_parquet_limits(tmp_path: Path):
    # 1. Exact boundary CSV succeeds
    csv_ok = tmp_path / "ok.csv"
    pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]}).to_csv(csv_ok, index=False)
    df_ok = load_dataset(csv_ok, file_format="csv", max_rows=3, max_columns=2)
    assert len(df_ok) == 3

    # 2. Exceeding max_rows fails
    with pytest.raises(ValueError, match="row count"):
        load_dataset(csv_ok, file_format="csv", max_rows=2, max_columns=2)

    # 3. Exceeding max_columns fails
    with pytest.raises(ValueError, match="column count"):
        load_dataset(csv_ok, file_format="csv", max_rows=10, max_columns=1)

    # 4. Parquet uncompressed size limit and row/col limits
    pq_ok = tmp_path / "ok.parquet"
    pd.DataFrame({"a": list(range(100)), "b": ["val" * 10] * 100}).to_parquet(
        pq_ok, index=False
    )
    assert len(load_dataset(pq_ok, file_format="parquet")) == 100

    with pytest.raises(ValueError, match="uncompressed size"):
        load_dataset(
            pq_ok,
            file_format="parquet",
            max_parquet_uncompressed_bytes=10,
        )

    # 5. Malformed Parquet fails safely
    bad_pq = tmp_path / "bad.parquet"
    bad_pq.write_bytes(b"PAR1not_valid_parquet_bodyPAR1")
    with pytest.raises(Exception):
        load_dataset(bad_pq, file_format="parquet")


def test_data003_env_config_cell_count_and_csv_field_size_limits(
    tmp_path: Path, monkeypatch
):
    # 1. Environment variables configure load_dataset dynamically
    monkeypatch.setenv("MAX_DATASET_ROWS", "10")
    monkeypatch.setenv("MAX_DATASET_COLUMNS", "5")
    monkeypatch.setenv("MAX_DATASET_CELLS", "6")
    monkeypatch.setenv("MAX_CSV_FIELD_SIZE_BYTES", "16")

    # 3 rows x 2 cols = 6 cells (at cell limit) succeeds
    csv_at_cap = tmp_path / "at_cap.csv"
    csv_at_cap.write_text("a,b\n1,2\n3,4\n5,6\n", encoding="utf-8")
    df_at = load_dataset(csv_at_cap, file_format="csv")
    assert len(df_at) == 3

    # 4 rows x 2 cols = 8 cells (> MAX_DATASET_CELLS=6) rejected
    csv_over_cap = tmp_path / "over_cap.csv"
    csv_over_cap.write_text("a,b\n1,2\n3,4\n5,6\n7,8\n", encoding="utf-8")
    with pytest.raises(ValueError, match="total cell count"):
        load_dataset(csv_over_cap, file_format="csv")

    # 2. CSV field size: at limit (16 bytes) succeeds, above limit (17 bytes) fails
    csv_field_at = tmp_path / "field_at.csv"
    csv_field_at.write_text(f"a,b\n{'x' * 16},ok\n", encoding="utf-8")
    assert len(load_dataset(csv_field_at, file_format="csv")) == 1

    csv_field_over = tmp_path / "field_over.csv"
    csv_field_over.write_text(f"a,b\n{'x' * 17},ok\n", encoding="utf-8")
    with pytest.raises(ValueError, match="maximum allowed byte length"):
        load_dataset(csv_field_over, file_format="csv")

    # Multibyte UTF-8 (6 * 3 = 18 bytes > 16 bytes) rejected by byte length
    csv_utf8_over = tmp_path / "utf8_over.csv"
    csv_utf8_over.write_text("a,b\n" + ("中" * 6) + ",ok\n", encoding="utf-8")
    with pytest.raises(ValueError, match="maximum allowed byte length"):
        load_dataset(csv_utf8_over, file_format="csv")

    # Invalid env var rejected
    monkeypatch.setenv("MAX_DATASET_CELLS", "0")
    with pytest.raises(ValueError, match="MAX_DATASET_CELLS"):
        load_dataset(csv_at_cap, file_format="csv")


def test_data004_synthesis_and_dp_hyperparameter_bounds():
    # Valid boundary configs
    c_ok = CTGANConfig(epochs=MAX_CTGAN_EPOCHS, batch_size=MAX_BATCH_SIZE, pac=64)
    assert c_ok.epochs == MAX_CTGAN_EPOCHS
    t_ok = TVAEConfig(epochs=1, batch_size=1, loss_factor=100)
    assert t_ok.loss_factor == 100
    g_ok = GaussianCopulaConfig(min_eigenvalue=1e-12)
    assert g_ok.min_eigenvalue == 1e-12
    dp_ok = DPConfig(
        target_epsilon=MIN_DP_EPSILON,
        max_grad_norm=MAX_DP_GRAD_NORM,
        epochs=MAX_DP_EPOCHS,
        batch_size=MAX_DP_BATCH_SIZE,
        learning_rate=MAX_DP_LEARNING_RATE,
        latent_dim=MAX_DP_LATENT_DIM,
    )
    assert dp_ok.target_epsilon == MIN_DP_EPSILON

    # CTGAN invalid bounds & types
    with pytest.raises(ValueError):
        CTGANConfig(epochs=0)
    with pytest.raises(ValueError):
        CTGANConfig(epochs=MAX_CTGAN_EPOCHS + 1)
    with pytest.raises(ValueError):
        CTGANConfig(batch_size=MAX_BATCH_SIZE + 2, pac=2)
    with pytest.raises(ValueError):
        CTGANConfig(pac=MAX_CTGAN_PAC + 1, batch_size=(MAX_CTGAN_PAC + 1) * 2)
    with pytest.raises(ValueError):
        CTGANConfig(epochs=True)  # type: ignore[arg-type]

    # TVAE invalid bounds
    with pytest.raises(ValueError):
        TVAEConfig(batch_size=MAX_BATCH_SIZE + 1)
    with pytest.raises(ValueError):
        TVAEConfig(loss_factor=101)

    # GaussianCopula NaN / Inf / out-of-range
    with pytest.raises(ValueError):
        GaussianCopulaConfig(min_eigenvalue=float("nan"))
    with pytest.raises(ValueError):
        GaussianCopulaConfig(min_eigenvalue=float("inf"))
    with pytest.raises(ValueError):
        GaussianCopulaConfig(min_eigenvalue=2.0)

    # DPConfig invalid bounds, NaN, Inf, bool-as-int
    for kwargs in [
        {"target_epsilon": 0.001},
        {"target_epsilon": MAX_DP_EPSILON + 1.0},
        {"target_epsilon": float("nan")},
        {"target_epsilon": float("inf")},
        {"delta": 1e-15},
        {"delta": 1.0},
        {"max_grad_norm": 0.0},
        {"max_grad_norm": MAX_DP_GRAD_NORM + 1.0},
        {"batch_size": 0},
        {"batch_size": MAX_DP_BATCH_SIZE + 1},
        {"batch_size": True},
        {"learning_rate": 1e-8},
        {"learning_rate": 2.0},
        {"learning_rate": float("nan")},
        {"latent_dim": 1},
        {"latent_dim": MAX_DP_LATENT_DIM + 1},
        {"numerical_bounds": {"age": (float("nan"), 10.0)}},
    ]:
        with pytest.raises(ValueError):
            DPConfig(**kwargs)
