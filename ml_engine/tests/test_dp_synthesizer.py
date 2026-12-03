import numpy as np
import pandas as pd
import pytest

from synthforge_engine.differential_privacy import (
    DPConfig,
    DPVAESynthesizer,
    run_dp_synthesis_file,
)


def _make_dp_df(n: int = 40) -> pd.DataFrame:
    rng = np.random.default_rng(7)
    return pd.DataFrame(
        {
            "customer_id": np.arange(1, n + 1),
            "age": rng.integers(20, 65, size=n),
            "income": rng.normal(55000, 12000, size=n).round(2),
            "dept": rng.choice(["IT", "HR", "Finance"], size=n),
        }
    )


def test_dp_config_validation():
    with pytest.raises(ValueError, match="target_epsilon"):
        DPConfig(target_epsilon=0)

    with pytest.raises(ValueError, match="delta"):
        DPConfig(delta=1.0)

    with pytest.raises(ValueError, match="max_grad_norm"):
        DPConfig(max_grad_norm=-1.0)

    with pytest.raises(ValueError, match="torchcsprng"):
        DPConfig(secure_mode=True)


def test_dp_requires_public_categorical_vocabulary():
    df = _make_dp_df(20)
    cfg = DPConfig(
        target_epsilon=5.0,
        epochs=2,
        batch_size=10,
        numerical_bounds={"age": (18, 80), "income": (10000, 150000)},
        # Intentionally omit categorical_vocabularies for 'dept'
    )
    with pytest.raises(ValueError, match="categorical_vocabularies"):
        DPVAESynthesizer(cfg).fit(df)


def test_dp_vae_training_accounting_and_exports(tmp_path):
    df = _make_dp_df(40)
    cfg = DPConfig(
        num_rows=25,
        target_epsilon=5.0,
        delta=1e-5,
        max_grad_norm=1.0,
        epochs=3,
        batch_size=16,
        numerical_bounds={"age": (18, 80), "income": (10000, 150000)},
        categorical_vocabularies={"dept": ["IT", "HR", "Finance"]},
        output_format="parquet",
    )
    res = DPVAESynthesizer(cfg).fit_sample(df)
    syn = res.synthetic_df

    assert len(syn) == 25
    assert "customer_id" not in syn.columns
    assert set(syn["dept"].unique()).issubset({"IT", "HR", "Finance"})
    assert syn["age"].min() >= 18
    assert syn["age"].max() <= 80

    acct = res.metadata["accountant"]
    assert acct["epsilon"] <= cfg.target_epsilon * 1.01
    assert acct["delta"] == 1e-5
    assert acct["noise_multiplier"] > 0
    assert acct["training_steps"] > 0
    assert acct["adjacency"] == "add_remove_one"
    assert acct["privacy_unit"] == "one_record"
    assert acct["dp_status"] == "experimental"

    # CSV and Parquet file outputs
    csv_in = tmp_path / "in.csv"
    df.to_csv(csv_in, index=False)

    pq_out = tmp_path / "dp.parquet"
    meta_pq = run_dp_synthesis_file(csv_in, pq_out, cfg)
    assert pq_out.is_file()
    assert meta_pq["artifact_format"] == "parquet"

    cfg_csv = DPConfig(
        num_rows=15,
        target_epsilon=5.0,
        epochs=2,
        batch_size=16,
        numerical_bounds={"age": (18, 80), "income": (10000, 150000)},
        categorical_vocabularies={"dept": ["IT", "HR", "Finance"]},
        output_format="csv",
    )
    csv_out = tmp_path / "dp.csv"
    meta_csv = run_dp_synthesis_file(csv_in, csv_out, cfg_csv)
    assert csv_out.is_file()
    assert meta_csv["artifact_format"] == "csv"
