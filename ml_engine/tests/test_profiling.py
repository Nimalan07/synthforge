import pandas as pd

from synthforge_engine.profiling import profile_dataframe


def test_profile_clean_customer_dataset():
    df = pd.DataFrame(
        {
            "customer_id": [1, 2, 3, 4, 5],
            "age": [22, 35, 29, 45, 31],
            "income": [25000, 55000, 42000, 78000, 48000],
            "gender": ["Male", "Female", "Male", "Female", "Male"],
            "purchased": [0, 1, 1, 0, 1],
        }
    )

    report = profile_dataframe(df)
    assert report["dimensions"] == {"row_count": 5, "column_count": 5}
    assert report["schema"]["customer_id"]["inferred_type"] == "identifier"
    assert report["schema"]["age"]["inferred_type"] == "numerical"
    assert report["schema"]["income"]["inferred_type"] == "numerical"
    assert report["schema"]["gender"]["inferred_type"] == "categorical"
    assert report["schema"]["purchased"]["inferred_type"] == "binary"

    assert report["numerical"]["age"]["min"] == 22.0
    assert report["numerical"]["age"]["max"] == 45.0
    assert report["categorical"]["gender"]["unique_count"] == 2
    assert report["missing"]["missing_cells"] == 0
    assert report["duplicates"]["duplicate_rows"] == 0
    assert report["quality"]["completeness_score"] == 100.0


def test_profile_edge_cases_missing_duplicates_empty_mixed_pii():
    df = pd.DataFrame(
        {
            "email": ["a@example.com", "b@example.com", "c@example.com", None],
            "full_name": ["Alice Smith", "Bob Jones", "Carol Lee", "Dan Ray"],
            "mixed_col": ["10", "20", "30", "not_a_number"],
            "const_col": ["same", "same", "same", "same"],
            "empty_col": [None, None, None, None],
        }
    )
    # Add an exact duplicate row
    df = pd.concat([df, df.iloc[[0]]], ignore_index=True)

    report = profile_dataframe(df)
    assert report["duplicates"]["duplicate_rows"] == 1
    assert "empty_col" in report["quality"]["empty_columns"]
    assert "const_col" in report["quality"]["constant_columns"]
    assert "mixed_col" in report["quality"]["mixed_type_columns"]
    assert report["missing"]["columns"]["empty_col"]["missing_percentage"] == 100.0

    pii_cols = {item["column"]: item["pii_types"] for item in report["pii_warnings"]}
    assert "email" in pii_cols and "email" in pii_cols["email"]
    assert "full_name" in pii_cols and "name" in pii_cols["full_name"]
