from pathlib import Path
from typing import Any

import pandas as pd
import torch

from synthforge_engine.differential_privacy.models import TabularVAE
from synthforge_engine.differential_privacy.preprocessing import (
    DPTabularPreprocessor,
)
from synthforge_engine.differential_privacy.schemas import (
    DPConfig,
    DPSynthesisResult,
)
from synthforge_engine.differential_privacy.trainer import train_dp_vae
from synthforge_engine.ingestion.csv_security import write_safe_csv
from synthforge_engine.ingestion.loader import load_dataset


class DPVAESynthesizer:
    """Experimental Differentially Private Tabular VAE trained with Opacus DP-SGD."""

    def __init__(self, config: DPConfig | None = None) -> None:
        self.config = config or DPConfig()
        self.preprocessor: DPTabularPreprocessor | None = None
        self.model: TabularVAE | None = None
        self.accountant_report: dict[str, Any] | None = None
        self.train_row_count: int = 0
        self.is_fitted: bool = False

    def fit(self, df: pd.DataFrame) -> "DPVAESynthesizer":
        if df.empty or len(df) < 4:
            raise ValueError("DPVAESynthesizer requires at least 4 training rows")
        if self.config.delta >= 1.0 / float(len(df)):
            raise ValueError(
                f"delta ({self.config.delta}) must be strictly less than 1/N ({1.0 / len(df):.6g}) for meaningful record-level DP"
            )

        self.train_row_count = int(len(df))
        self.preprocessor = DPTabularPreprocessor(
            numerical_bounds=self.config.numerical_bounds,
            categorical_vocabularies=self.config.categorical_vocabularies,
            public_schema=self.config.public_schema,
            strict_public_metadata=self.config.strict_public_metadata,
            exclude_identifiers=self.config.exclude_identifiers,
        )
        encoded = self.preprocessor.fit_transform(df)
        self.model, self.accountant_report = train_dp_vae(encoded, self.config)
        self.is_fitted = True
        return self

    def sample(self, num_rows: int) -> pd.DataFrame:
        if not self.is_fitted or self.model is None or self.preprocessor is None:
            raise RuntimeError("DPVAESynthesizer must be fitted before calling sample()")
        if num_rows <= 0:
            raise ValueError("num_rows must be a positive integer")

        if self.config.deterministic_noise:
            torch.manual_seed(self.config.random_seed + 1000)
        self.model.eval()
        with torch.no_grad():
            z = torch.randn(num_rows, self.model.latent_dim)
            decoded = self.model.decode(z).cpu().numpy()

        return self.preprocessor.inverse_transform(decoded)

    def fit_sample(
        self,
        df: pd.DataFrame,
        num_rows: int | None = None,
    ) -> DPSynthesisResult:
        self.fit(df)
        target_rows = num_rows or self.config.num_rows or self.train_row_count
        synthetic_df = self.sample(target_rows)
        assert self.accountant_report is not None
        assert self.preprocessor is not None

        assumptions = [
            "Record-level (add/remove one record) differential privacy via Opacus DP-SGD.",
            "Numerical bounds and categorical vocabularies are treated as public/data-independent metadata.",
        ]
        if self.config.strict_public_metadata:
            assumptions.append(
                "Strict public metadata mode enabled: column types and bounds derived exclusively from caller-supplied public_schema."
            )
        else:
            assumptions.append(
                "Column schema inference (detect_schema) inspects input column types; enable strict_public_metadata with public_schema for data-independent preprocessing."
            )
        if not self.config.secure_mode:
            assumptions.append(
                "Prototype mode (secure_mode=False because torchcsprng is not installed; uses standard PyTorch PRNG seeded via secrets); not for production DP release."
            )
        else:
            assumptions.append(
                "Secure RNG enabled (torchcsprng), but full end-to-end DP certification has not been completed (secure_rng_unaudited)."
            )
        if self.preprocessor.used_default_bounds:
            assumptions.append(
                f"Data-independent default bounds [0, 100000] used for: {', '.join(self.preprocessor.used_default_bounds)}"
            )

        metadata = {
            "generator": "dp_vae",
            "rows_requested": target_rows,
            "rows_generated": int(len(synthetic_df)),
            "columns_synthesized": list(self.preprocessor.columns),
            "excluded_columns": dict(self.preprocessor.excluded_columns),
            "accountant": dict(self.accountant_report),
            "assumptions": assumptions,
            "dp_status": self.accountant_report["dp_status"],
        }
        return DPSynthesisResult(synthetic_df=synthetic_df, metadata=metadata)


def run_dp_synthesis_file(
    input_path: str | Path,
    output_path: str | Path,
    config: DPConfig,
    input_format: str | None = None,
) -> dict[str, Any]:
    df = load_dataset(input_path, file_format=input_format)
    result = DPVAESynthesizer(config).fit_sample(df, num_rows=config.num_rows)

    dest = Path(output_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if config.output_format == "parquet":
        result.synthetic_df.to_parquet(dest, index=False)
    else:
        write_safe_csv(result.synthetic_df, dest, index=False)

    metadata = dict(result.metadata)
    metadata["artifact_format"] = config.output_format
    metadata["artifact_size_bytes"] = int(dest.stat().st_size)
    return metadata
