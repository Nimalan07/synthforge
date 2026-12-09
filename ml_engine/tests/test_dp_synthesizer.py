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


def test_dp_zero_step_training_guard(monkeypatch):
    from opacus import PrivacyEngine

    from synthforge_engine.differential_privacy.accountant import build_accountant_report
    from synthforge_engine.differential_privacy.trainer import train_dp_vae

    with pytest.raises(ValueError, match="zero optimizer steps"):
        build_accountant_report(
            PrivacyEngine(),
            target_epsilon=3.0,
            delta=1e-5,
            noise_multiplier=1.0,
            max_grad_norm=1.0,
            sample_rate=0.5,
            epochs=1,
            training_steps=0,
            secure_rng=False,
        )

    def _empty_make_private(self, module, optimizer, data_loader, **kwargs):
        return module, optimizer, []

    monkeypatch.setattr(PrivacyEngine, "make_private_with_epsilon", _empty_make_private)

    x = np.random.default_rng(0).normal(size=(16, 4)).astype(np.float32)
    cfg = DPConfig(
        target_epsilon=5.0,
        delta=1e-5,
        max_grad_norm=1.0,
        epochs=1,
        batch_size=8,
        latent_dim=4,
        learning_rate=1e-3,
        secure_mode=False,
        deterministic_noise=True,
        random_seed=42,
    )
    with pytest.raises(ValueError, match="0 optimizer steps"):
        train_dp_vae(x, cfg)


def test_dp_experimental_randomness_vs_deterministic_test_mode():
    df = _make_dp_df(40)
    base_kwargs = dict(
        num_rows=10,
        target_epsilon=8.0,
        epochs=2,
        batch_size=16,
        numerical_bounds={"age": (18, 80), "income": (10000, 150000)},
        categorical_vocabularies={"dept": ["IT", "HR", "Finance"]},
    )

    res_a = DPVAESynthesizer(DPConfig(**base_kwargs, deterministic_noise=False)).fit_sample(df)
    res_b = DPVAESynthesizer(DPConfig(**base_kwargs, deterministic_noise=False)).fit_sample(df)

    assert res_a.metadata["accountant"]["noise_seed_source"] == "secrets_prng"
    assert res_a.metadata["dp_status"] == "experimental"
    assert res_a.metadata["dp_status"] != "dp_verified"
    assert not res_a.synthetic_df.equals(res_b.synthetic_df)

    det_a = DPVAESynthesizer(
        DPConfig(**base_kwargs, deterministic_noise=True, random_seed=123)
    ).fit_sample(df)
    det_b = DPVAESynthesizer(
        DPConfig(**base_kwargs, deterministic_noise=True, random_seed=123)
    ).fit_sample(df)

    assert det_a.metadata["accountant"]["noise_seed_source"] == "deterministic_test_seed"
    assert det_a.metadata["dp_status"] == "experimental"
    assert det_a.synthetic_df.equals(det_b.synthetic_df)


def test_dp_privacy_status_taxonomy_and_epsilon_budget_boundaries(monkeypatch):
    from opacus import PrivacyEngine

    from synthforge_engine.differential_privacy.accountant import build_accountant_report
    from synthforge_engine.differential_privacy.trainer import train_dp_vae

    class _StubAccountant:
        @staticmethod
        def mechanism():
            return "rdp"

    class _StubEngine:
        accountant = _StubAccountant()

        def __init__(self, eps=None, exc=None):
            self._eps = eps
            self._exc = exc

        def get_epsilon(self, delta):
            if self._exc is not None:
                raise self._exc
            return self._eps

    # Below target
    rep_below = build_accountant_report(
        _StubEngine(eps=2.5),
        target_epsilon=3.0,
        delta=1e-5,
        noise_multiplier=1.1,
        max_grad_norm=1.0,
        sample_rate=0.4,
        epochs=2,
        training_steps=4,
        secure_rng=False,
    )
    assert rep_below["dp_status"] == "experimental"
    assert rep_below["budget_exceeded"] is False

    # Equal to target
    rep_equal = build_accountant_report(
        _StubEngine(eps=3.0),
        target_epsilon=3.0,
        delta=1e-5,
        noise_multiplier=1.1,
        max_grad_norm=1.0,
        sample_rate=0.4,
        epochs=2,
        training_steps=4,
        secure_rng=False,
    )
    assert rep_equal["dp_status"] == "experimental"
    assert rep_equal["budget_exceeded"] is False

    # Within tolerance (1e-6)
    rep_within = build_accountant_report(
        _StubEngine(eps=3.0 + 5e-7),
        target_epsilon=3.0,
        delta=1e-5,
        noise_multiplier=1.1,
        max_grad_norm=1.0,
        sample_rate=0.4,
        epochs=2,
        training_steps=4,
        secure_rng=False,
        epsilon_tolerance=1e-6,
    )
    assert rep_within["dp_status"] == "experimental"
    assert rep_within["budget_exceeded"] is False

    # secure_rng=True -> secure_rng_unaudited (never dp_verified)
    rep_secure = build_accountant_report(
        _StubEngine(eps=2.9),
        target_epsilon=3.0,
        delta=1e-5,
        noise_multiplier=1.1,
        max_grad_norm=1.0,
        sample_rate=0.4,
        epochs=2,
        training_steps=4,
        secure_rng=True,
    )
    assert rep_secure["dp_status"] == "secure_rng_unaudited"
    assert rep_secure["dp_status"] != "dp_verified"

    # Beyond tolerance -> budget_exceeded in report and ValueError from trainer
    rep_over = build_accountant_report(
        _StubEngine(eps=3.0 + 2e-6),
        target_epsilon=3.0,
        delta=1e-5,
        noise_multiplier=1.1,
        max_grad_norm=1.0,
        sample_rate=0.4,
        epochs=2,
        training_steps=4,
        secure_rng=False,
        epsilon_tolerance=1e-6,
    )
    assert rep_over["budget_exceeded"] is True
    assert rep_over["dp_status"] == "budget_exceeded"

    monkeypatch.setattr(PrivacyEngine, "get_epsilon", lambda self, delta: 9.5)
    x = np.random.default_rng(0).normal(size=(16, 4)).astype(np.float32)
    with pytest.raises(ValueError, match="Privacy budget exceeded"):
        train_dp_vae(
            x,
            DPConfig(
                target_epsilon=5.0,
                epochs=1,
                batch_size=8,
                latent_dim=4,
                deterministic_noise=True,
            ),
        )

    # Accountant failure
    with pytest.raises(ValueError, match="Privacy accountant failed"):
        build_accountant_report(
            _StubEngine(exc=RuntimeError("boom")),
            target_epsilon=3.0,
            delta=1e-5,
            noise_multiplier=1.1,
            max_grad_norm=1.0,
            sample_rate=0.4,
            epochs=2,
            training_steps=4,
            secure_rng=False,
        )


def test_dp_strict_public_metadata_and_public_schema(monkeypatch):
    from synthforge_engine.differential_privacy import preprocessing as dp_preproc

    df = _make_dp_df(40)

    def _forbid_detect_schema(_df):
        raise AssertionError("detect_schema must not be called in strict_public_metadata mode")

    monkeypatch.setattr(dp_preproc, "detect_schema", _forbid_detect_schema)

    cfg = DPConfig(
        num_rows=12,
        target_epsilon=8.0,
        epochs=2,
        batch_size=16,
        numerical_bounds={"age": (18, 80), "income": (10000, 150000)},
        categorical_vocabularies={"dept": ["IT", "HR", "Finance"]},
        public_schema={
            "customer_id": "identifier",
            "age": "integer",
            "income": "numerical",
            "dept": "categorical",
        },
        strict_public_metadata=True,
    )
    synth = DPVAESynthesizer(cfg)
    res = synth.fit_sample(df)
    out = res.synthetic_df

    assert len(out) == 12
    assert list(out.columns) == ["age", "income", "dept"]
    assert pd.api.types.is_integer_dtype(out["age"])
    assert pd.api.types.is_float_dtype(out["income"])

    # Missing public_schema in strict mode
    with pytest.raises(ValueError, match="public_schema"):
        DPConfig(
            num_rows=10,
            numerical_bounds={"age": (18, 80)},
            strict_public_metadata=True,
        )

    # Invalid public_schema type
    with pytest.raises(ValueError, match="Unsupported public_schema type"):
        DPConfig(
            num_rows=10,
            public_schema={"age": "float"},
            strict_public_metadata=True,
        )

    # Column in public_schema not found in dataset
    bad_cfg = DPConfig(
        num_rows=10,
        numerical_bounds={"age": (18, 80), "missing_col": (0, 10)},
        public_schema={"age": "integer", "missing_col": "numerical"},
        strict_public_metadata=True,
    )
    with pytest.raises(ValueError, match="was not found in dataset"):
        DPVAESynthesizer(bad_cfg).fit_sample(df)

    # Missing numerical_bounds for numerical column in strict mode
    no_bounds_cfg = DPConfig(
        num_rows=10,
        numerical_bounds={"age": (18, 80)},
        categorical_vocabularies={"dept": ["IT", "HR", "Finance"]},
        public_schema={
            "customer_id": "identifier",
            "age": "integer",
            "income": "numerical",
            "dept": "categorical",
        },
        strict_public_metadata=True,
    )
    with pytest.raises(ValueError, match="numerical_bounds"):
        DPVAESynthesizer(no_bounds_cfg).fit_sample(df)

