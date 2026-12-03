import pandas as pd

from synthforge_engine.preprocessing.encoding import (
    fit_transform_encoding,
    transform_encoding,
)
from synthforge_engine.preprocessing.schemas import EncodingConfig


def test_label_encoding_handles_unseen_safely():
    train = pd.DataFrame({"city": ["NYC", "LA", "NYC"], "age": [20, 30, 40]})
    test = pd.DataFrame({"city": ["LA", "Tokyo"], "age": [25, 35]})

    train_out, state, meta = fit_transform_encoding(
        train, EncodingConfig(strategy="label", columns=["city"])
    )
    assert meta["encoded_columns"] == ["city"]
    assert train_out["city"].tolist() == [1, 0, 1]

    test_out = transform_encoding(test, state)
    assert test_out["city"].tolist() == [0, -1]


def test_onehot_encoding_handles_unseen_safely():
    train = pd.DataFrame({"color": ["red", "blue"], "x": [1, 2]})
    test = pd.DataFrame({"color": ["red", "green"], "x": [3, 4]})

    train_out, state, meta = fit_transform_encoding(
        train, EncodingConfig(strategy="onehot", columns=["color"])
    )
    assert "color_blue" in train_out.columns
    assert "color_red" in train_out.columns

    test_out = transform_encoding(test, state)
    assert test_out.loc[1, "color_red"] == 0.0
    assert test_out.loc[1, "color_blue"] == 0.0
