import numpy as np
import pandas as pd

from synthforge_engine.synthesis import (
    GaussianCopulaConfig,
    GaussianCopulaSynthesizer,
)


def test_basic_generation_distributions_and_correlation():
    rng = np.random.default_rng(123)
    age = rng.integers(22, 60, size=300)
    salary = age * 1500 + rng.normal(0, 3000, size=300)
    dept = rng.choice(["IT", "HR", "Finance"], size=300, p=[0.5, 0.3, 0.2])
    active = rng.choice([True, False], size=300, p=[0.8, 0.2])

    df = pd.DataFrame(
        {
            "age": age,
            "salary": salary,
            "department": dept,
            "is_active": active,
        }
    )

    synth = GaussianCopulaSynthesizer(GaussianCopulaConfig(random_seed=42))
    result = synth.fit_sample(df, num_rows=400)
    syn = result.synthetic_df

    assert len(syn) == 400
    assert list(syn.columns) == ["age", "salary", "department", "is_active"]
    assert abs(syn["age"].mean() - df["age"].mean()) < 4.0
    assert abs(syn["salary"].mean() - df["salary"].mean()) < 5000.0
    assert set(syn["department"].dropna().unique()).issubset({"IT", "HR", "Finance"})
    assert set(syn["is_active"].dropna().unique()).issubset({True, False})

    # Positive correlation between age and salary should be preserved
    orig_corr = df["age"].corr(df["salary"])
    syn_corr = syn["age"].astype(float).corr(syn["salary"].astype(float))
    assert orig_corr > 0.7
    assert syn_corr > 0.6


def test_random_seed_reproducibility():
    df = pd.DataFrame(
        {
            "x": [1.0, 2.0, 3.0, 4.0, 5.0],
            "cat": ["A", "B", "A", "C", "B"],
        }
    )
    res1 = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=99)
    ).fit_sample(df, num_rows=50)
    res2 = GaussianCopulaSynthesizer(
        GaussianCopulaConfig(random_seed=99)
    ).fit_sample(df, num_rows=50)

    pd.testing.assert_frame_equal(res1.synthetic_df, res2.synthetic_df)
