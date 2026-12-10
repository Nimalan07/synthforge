from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

from synthforge_engine.ingestion.csv_security import write_safe_csv
from synthforge_engine.ingestion.loader import load_dataset
from synthforge_engine.synthesis.base import BaseSynthesizer
from synthforge_engine.synthesis.ctgan import CTGANSynthesizer
from synthforge_engine.synthesis.gaussian_copula import GaussianCopulaSynthesizer
from synthforge_engine.synthesis.schemas import (
    CTGANConfig,
    GaussianCopulaConfig,
    SynthesisRequest,
    TVAEConfig,
)
from synthforge_engine.synthesis.tvae import TVAESynthesizer


@dataclass(frozen=True)
class GeneratorSpec:
    name: str
    display_name: str
    status: str  # "available" | "planned"
    description: str
    generator_class: type[BaseSynthesizer] | None = None
    config_class: type[Any] | None = None
    privacy_notice: str = (
        "This generator does not provide differential privacy."
    )


_REGISTRY: dict[str, GeneratorSpec] = {}


def register_generator(spec: GeneratorSpec) -> None:
    key = spec.name.strip().lower()
    _REGISTRY[key] = spec


def list_generators() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "display_name": spec.display_name,
            "status": spec.status,
            "description": spec.description,
            "privacy_notice": spec.privacy_notice,
        }
        for spec in _REGISTRY.values()
    ]


def get_generator_spec(algorithm: str) -> GeneratorSpec:
    key = algorithm.strip().lower()
    if key not in _REGISTRY:
        available = ", ".join(
            s.name for s in _REGISTRY.values() if s.status == "available"
        )
        raise ValueError(
            f"Unknown synthesis algorithm '{algorithm}'. Available: {available}"
        )
    spec = _REGISTRY[key]
    if spec.status != "available" or spec.generator_class is None:
        raise ValueError(
            f"Synthesis algorithm '{algorithm}' is currently '{spec.status}' and not yet available"
        )
    return spec


def get_generator(algorithm: str) -> type[BaseSynthesizer]:
    spec = get_generator_spec(algorithm)
    assert spec.generator_class is not None
    return spec.generator_class


def build_generator(request: SynthesisRequest) -> BaseSynthesizer:
    spec = get_generator_spec(request.algorithm)
    assert spec.generator_class is not None

    if spec.config_class is None:
        return spec.generator_class()

    allowed_fields = {f.name for f in fields(spec.config_class)}
    unknown_keys = set(request.parameters.keys()) - allowed_fields
    if unknown_keys:
        raise ValueError(
            f"Unsupported parameters for '{request.algorithm}': {sorted(unknown_keys)}"
        )

    config_kwargs = dict(request.parameters)
    config_kwargs["num_rows"] = request.num_rows
    if "random_seed" in allowed_fields and request.random_seed is not None:
        config_kwargs["random_seed"] = request.random_seed

    config = spec.config_class(**config_kwargs)
    return spec.generator_class(config)


def run_synthesis_file(
    input_path: str | Path,
    output_path: str | Path,
    request: SynthesisRequest,
    input_format: str | None = None,
) -> dict[str, Any]:
    """Load dataset, run registered synthesizer, and write synthetic artifact."""
    df = load_dataset(input_path, file_format=input_format)
    generator = build_generator(request)
    result = generator.fit_sample(df, num_rows=request.num_rows)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if request.output_format == "parquet":
        result.synthetic_df.to_parquet(dest, index=False)
    else:
        write_safe_csv(result.synthetic_df, dest, index=False)

    metadata = dict(result.metadata)
    metadata["artifact_format"] = request.output_format
    metadata["artifact_size_bytes"] = int(dest.stat().st_size)
    return metadata


# Register built-in generators
register_generator(
    GeneratorSpec(
        name="gaussian_copula",
        display_name="Gaussian Copula",
        status="available",
        description="Statistical copula generator preserving marginal distributions and linear latent correlations.",
        generator_class=GaussianCopulaSynthesizer,
        config_class=GaussianCopulaConfig,
        privacy_notice="This generator does not provide differential privacy.",
    )
)
register_generator(
    GeneratorSpec(
        name="ctgan",
        display_name="CTGAN",
        status="available",
        description="Conditional Tabular GAN for complex mixed-type and imbalanced distributions.",
        generator_class=CTGANSynthesizer,
        config_class=CTGANConfig,
        privacy_notice="CTGAN does not provide differential privacy.",
    )
)
register_generator(
    GeneratorSpec(
        name="tvae",
        display_name="TVAE",
        status="available",
        description="Tabular Variational Autoencoder for continuous and discrete data.",
        generator_class=TVAESynthesizer,
        config_class=TVAEConfig,
        privacy_notice="TVAE does not provide differential privacy.",
    )
)
