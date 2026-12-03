import pandas as pd
import pytest

from synthforge_engine.synthesis import (
    GaussianCopulaConfig,
    GaussianCopulaSynthesizer,
    SynthesisRequest,
    build_generator,
    get_generator,
    list_generators,
)


def test_list_generators_includes_available_and_planned():
    gens = {g["name"]: g for g in list_generators()}
    assert gens["gaussian_copula"]["status"] == "available"
    assert gens["ctgan"]["status"] == "available"
    assert gens["tvae"]["status"] == "planned"


def test_get_generator_returns_gaussian_copula():
    cls = get_generator("gaussian_copula")
    assert cls is GaussianCopulaSynthesizer

    gen = cls(GaussianCopulaConfig(random_seed=42))
    df = pd.DataFrame({"age": [20, 30, 40], "dept": ["IT", "HR", "IT"]})
    gen.fit(df)
    syn = gen.sample(10)
    assert len(syn) == 10


def test_unknown_and_planned_generators_rejected():
    with pytest.raises(ValueError, match="Unknown synthesis algorithm"):
        get_generator("nonexistent_algo")

    with pytest.raises(ValueError, match="planned"):
        get_generator("tvae")


def test_build_generator_validates_parameters():
    req = SynthesisRequest(
        algorithm="gaussian_copula",
        num_rows=25,
        random_seed=7,
        parameters={"exclude_identifiers": True, "preserve_missingness": False},
    )
    gen = build_generator(req)
    assert isinstance(gen, GaussianCopulaSynthesizer)
    assert gen.config.random_seed == 7
    assert gen.config.preserve_missingness is False

    bad_req = SynthesisRequest(
        algorithm="gaussian_copula",
        num_rows=10,
        parameters={"unknown_param": 123},
    )
    with pytest.raises(ValueError, match="Unsupported parameters"):
        build_generator(bad_req)
