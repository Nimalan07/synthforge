import pandas as pd

from synthforge_engine.preprocessing import PreprocessingPipeline, run_preprocessing_file


def test_full_pipeline_preserves_identifiers_and_transforms_split(tmp_path):
    csv_in = tmp_path / "raw.csv"
    pq_out = tmp_path / "processed.parquet"
    csv_in.write_text(
        "customer_id,age,income,gender,signup_date\n"
        "1,22,25000,Male,2026-01-01\n"
        "2,,55000,Female,2026-01-02\n"
        "2,,55000,Female,2026-01-02\n"
        "3,30,40000,Male,2026-01-03\n",
        encoding="utf-8",
    )

    config = {
        "type_conversion": {
            "numeric_columns": ["age", "income"],
            "datetime_columns": ["signup_date"],
        },
        "missing_values": {"strategy": "median"},
        "duplicates": {"remove_duplicates": True},
        "encoding": {"strategy": "label", "columns": ["gender"]},
        "scaling": {"strategy": "minmax", "columns": ["age", "income"]},
        "output_format": "parquet",
    }

    report = run_preprocessing_file(csv_in, pq_out, config=config)
    assert pq_out.is_file()
    assert report["row_count_before"] == 4
    assert report["row_count_after"] == 3
    assert report["steps"]["duplicates"]["rows_removed"] == 1

    processed = pd.read_parquet(pq_out)
    assert "customer_id" in processed.columns
    assert processed["age"].min() == 0.0
    assert processed["age"].max() == 1.0

    # Verify transform() works on unseen data without refitting
    pipeline = PreprocessingPipeline(config)
    pipeline.fit_transform(pd.read_csv(csv_in))
    unseen = pd.DataFrame(
        {
            "customer_id": [99],
            "age": [26],
            "income": [40000],
            "gender": ["Other"],
            "signup_date": ["2026-02-01"],
        }
    )
    transformed_unseen = pipeline.transform(unseen)
    assert transformed_unseen["gender"].iloc[0] == -1
