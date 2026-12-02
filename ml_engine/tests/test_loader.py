import pandas as pd
import pytest

from synthforge_engine.ingestion.loader import load_dataset


def test_load_csv(tmp_path):
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("a,b\n1,2\n3,4\n", encoding="utf-8")

    df = load_dataset(csv_path)
    assert df.shape == (2, 2)
    assert list(df.columns) == ["a", "b"]


def test_load_parquet(tmp_path):
    pq_path = tmp_path / "sample.parquet"
    pd.DataFrame({"x": [10, 20], "y": ["a", "b"]}).to_parquet(pq_path, index=False)

    df = load_dataset(pq_path)
    assert df.shape == (2, 2)
    assert list(df.columns) == ["x", "y"]


def test_load_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_dataset(tmp_path / "missing.csv")


def test_load_unsupported_format_raises(tmp_path):
    txt_path = tmp_path / "notes.txt"
    txt_path.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported file format"):
        load_dataset(txt_path)
