import numpy as np
import pandas as pd
from scipy.stats import norm, rankdata

from synthforge_engine.synthesis.utils import clip_unit_interval


class NumericalMarginal:
    """Empirical CDF marginal distribution for numerical columns."""

    def __init__(self) -> None:
        self.missing_rate: float = 0.0
        self.sorted_values: np.ndarray = np.array([], dtype=float)
        self.is_constant: bool = False
        self.constant_value: float = 0.0
        self.is_integer: bool = False

    def fit(self, series: pd.Series) -> "NumericalMarginal":
        total = len(series)
        self.missing_rate = float(series.isna().sum()) / total if total > 0 else 0.0

        numeric = pd.to_numeric(series, errors="coerce").dropna()
        if len(numeric) == 0:
            raise ValueError(f"Column '{series.name}' has no valid numeric values")

        arr = numeric.to_numpy(dtype=float)
        self.sorted_values = np.sort(arr)
        self.is_integer = pd.api.types.is_integer_dtype(series) or bool(
            np.all(np.mod(arr, 1.0) == 0.0)
        )
        if np.min(arr) == np.max(arr):
            self.is_constant = True
            self.constant_value = float(arr[0])
        return self

    def to_gaussian(self, series: pd.Series, rng: np.random.Generator) -> np.ndarray:
        n = len(series)
        z = rng.normal(0.0, 1.0, size=n)
        numeric = pd.to_numeric(series, errors="coerce")
        valid_mask = numeric.notna().to_numpy()
        valid_vals = numeric[valid_mask].to_numpy(dtype=float)

        if len(valid_vals) == 0 or self.is_constant:
            return z

        ranks = rankdata(valid_vals, method="average")
        u = ranks / (len(valid_vals) + 1.0)
        u = clip_unit_interval(u)
        z[valid_mask] = norm.ppf(u)
        return z

    def from_gaussian(
        self,
        z: np.ndarray,
        rng: np.random.Generator,
        preserve_missingness: bool = True,
    ) -> pd.Series:
        n = len(z)
        if self.is_constant:
            values = np.full(n, self.constant_value, dtype=float)
        else:
            u = clip_unit_interval(norm.cdf(z))
            quantiles = np.linspace(0.0, 1.0, len(self.sorted_values))
            values = np.interp(u, quantiles, self.sorted_values)

        if self.is_integer:
            values = np.rint(values)

        if preserve_missingness and self.missing_rate > 0.0:
            missing_mask = rng.random(n) < self.missing_rate
            series = pd.Series(values, dtype="float64")
            series[missing_mask] = np.nan
            if self.is_integer:
                return series.astype("Int64")
            return series

        if self.is_integer:
            return pd.Series(values.astype(np.int64))
        return pd.Series(values, dtype="float64")


class CategoricalMarginal:
    """Frequency-interval marginal distribution for categorical and boolean columns."""

    def __init__(self) -> None:
        self.missing_rate: float = 0.0
        self.categories: list = []
        self.probabilities: np.ndarray = np.array([], dtype=float)
        self.cum_probs: np.ndarray = np.array([], dtype=float)
        self.intervals: dict = {}

    def fit(self, series: pd.Series) -> "CategoricalMarginal":
        total = len(series)
        self.missing_rate = float(series.isna().sum()) / total if total > 0 else 0.0

        non_null = series.dropna()
        if len(non_null) == 0:
            raise ValueError(f"Column '{series.name}' has no non-null categories")

        counts = non_null.value_counts()
        self.categories = counts.index.tolist()
        probs = counts.to_numpy(dtype=float) / float(len(non_null))
        self.probabilities = probs
        self.cum_probs = np.concatenate(([0.0], np.cumsum(probs)))
        self.cum_probs[-1] = 1.0

        self.intervals = {
            cat: (float(self.cum_probs[i]), float(self.cum_probs[i + 1]))
            for i, cat in enumerate(self.categories)
        }
        return self

    def to_gaussian(self, series: pd.Series, rng: np.random.Generator) -> np.ndarray:
        n = len(series)
        z = rng.normal(0.0, 1.0, size=n)
        if len(self.categories) <= 1:
            return z

        valid_mask = series.notna().to_numpy()
        u_vals = np.empty(int(valid_mask.sum()), dtype=float)
        for idx, val in enumerate(series[valid_mask].tolist()):
            low, high = self.intervals.get(val, (0.0, 1.0))
            u_vals[idx] = rng.uniform(low, high)

        z[valid_mask] = norm.ppf(clip_unit_interval(u_vals))
        return z

    def from_gaussian(
        self,
        z: np.ndarray,
        rng: np.random.Generator,
        preserve_missingness: bool = True,
    ) -> pd.Series:
        n = len(z)
        if len(self.categories) == 1:
            sampled = [self.categories[0]] * n
        else:
            u = clip_unit_interval(norm.cdf(z))
            indices = np.searchsorted(self.cum_probs, u, side="right") - 1
            indices = np.clip(indices, 0, len(self.categories) - 1)
            sampled = [self.categories[int(i)] for i in indices]

        series = pd.Series(sampled)
        if preserve_missingness and self.missing_rate > 0.0:
            missing_mask = rng.random(n) < self.missing_rate
            series = series.astype(object)
            series[missing_mask] = None
        return series
