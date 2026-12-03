from dataclasses import dataclass, field
from typing import Any


@dataclass
class TypeConversionConfig:
    numeric_columns: list[str] = field(default_factory=list)
    datetime_columns: list[str] = field(default_factory=list)
    auto_convert_numeric_strings: bool = False


@dataclass
class MissingValueConfig:
    strategy: str = "none"  # none, mean, median, mode, constant, drop_rows
    fill_value: Any = None
    column_strategies: dict[str, str] = field(default_factory=dict)
    drop_column_threshold: float | None = None
    drop_row_threshold: float | None = None


@dataclass
class DuplicateConfig:
    remove_duplicates: bool = False
    subset: list[str] | None = None
    keep: str = "first"


@dataclass
class EncodingConfig:
    strategy: str = "none"  # none, label, onehot
    columns: list[str] | None = None
    handle_unknown: str = "ignore"


@dataclass
class ScalingConfig:
    strategy: str = "none"  # none, standard, minmax, robust
    columns: list[str] | None = None


@dataclass
class PreprocessingConfig:
    type_conversion: TypeConversionConfig = field(default_factory=TypeConversionConfig)
    missing_values: MissingValueConfig = field(default_factory=MissingValueConfig)
    duplicates: DuplicateConfig = field(default_factory=DuplicateConfig)
    encoding: EncodingConfig = field(default_factory=EncodingConfig)
    scaling: ScalingConfig = field(default_factory=ScalingConfig)
    output_format: str = "parquet"  # parquet or csv

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "PreprocessingConfig":
        if not data:
            return cls()
        return cls(
            type_conversion=TypeConversionConfig(**data.get("type_conversion", {})),
            missing_values=MissingValueConfig(**data.get("missing_values", {})),
            duplicates=DuplicateConfig(**data.get("duplicates", {})),
            encoding=EncodingConfig(**data.get("encoding", {})),
            scaling=ScalingConfig(**data.get("scaling", {})),
            output_format=data.get("output_format", "parquet"),
        )
