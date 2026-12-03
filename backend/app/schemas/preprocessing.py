import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TypeConversionSchema(BaseModel):
    numeric_columns: list[str] = Field(default_factory=list)
    datetime_columns: list[str] = Field(default_factory=list)
    auto_convert_numeric_strings: bool = False


class MissingValueSchema(BaseModel):
    strategy: Literal["none", "mean", "median", "mode", "constant", "drop_rows"] = "none"
    fill_value: Any = None
    column_strategies: dict[str, Literal["none", "mean", "median", "mode", "constant", "drop_rows"]] = Field(
        default_factory=dict
    )
    drop_column_threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    drop_row_threshold: float | None = Field(default=None, ge=0.0, le=1.0)


class DuplicateSchema(BaseModel):
    remove_duplicates: bool = False
    subset: list[str] | None = None
    keep: Literal["first", "last"] = "first"


class EncodingSchema(BaseModel):
    strategy: Literal["none", "label", "onehot"] = "none"
    columns: list[str] | None = None
    handle_unknown: Literal["ignore"] = "ignore"


class ScalingSchema(BaseModel):
    strategy: Literal["none", "standard", "minmax", "robust"] = "none"
    columns: list[str] | None = None


class PreprocessingRequest(BaseModel):
    type_conversion: TypeConversionSchema = Field(default_factory=TypeConversionSchema)
    missing_values: MissingValueSchema = Field(default_factory=MissingValueSchema)
    duplicates: DuplicateSchema = Field(default_factory=DuplicateSchema)
    encoding: EncodingSchema = Field(default_factory=EncodingSchema)
    scaling: ScalingSchema = Field(default_factory=ScalingSchema)
    output_format: Literal["parquet", "csv"] = "parquet"


class PreprocessingRunRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    dataset_version_id: uuid.UUID
    status: str
    config: dict[str, Any]
    report: dict[str, Any] | None
    output_format: str | None
    output_file_size_bytes: int | None
    row_count: int | None
    column_count: int | None
    error_message: str | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime
