# Gaussian Copula Synthesizer (MVP)

## Overview

`GaussianCopulaSynthesizer` (`synthforge_engine.synthesis.GaussianCopulaSynthesizer`) generates tabular synthetic data by:

1. **Learning marginal distributions**:
   - Numerical columns use empirical CDFs with linear interpolation.
   - Categorical & boolean columns use frequency intervals with uniform intra-interval jitter so categories are not treated as ordered numbers.
2. **Transforming to Gaussian latent space**: Each column is mapped to standard normal variables via `scipy.stats.norm.ppf`.
3. **Estimating & stabilizing correlations**: Pearson correlation is computed in latent space and projected to a positive-definite correlation matrix (`stabilize_correlation_matrix`).
4. **Sampling & inverse transformation**: Multivariate normal samples are drawn and mapped back to original column types.

## Supported Columns & Exclusions

- **Supported**: Numerical, categorical, boolean, and binary columns.
- **Excluded by default**: `identifier` columns (when `exclude_identifiers=True`), `text`, `datetime`, and `empty` columns.

## Known Limitations

- **Not differentially private**: A Gaussian Copula is not DP-certified and can still memorize or leak information from real records. Dedicated privacy attacks and differential privacy mechanisms will be evaluated separately.
- **Independent missingness**: Per-column missingness rates are preserved independently; cross-column missingness patterns are not modeled in the MVP.
- **Linear latent correlations**: Captures Gaussian copula dependence, not arbitrary non-linear tail dependencies.

## Example Usage

```python
import pandas as pd
from synthforge_engine.synthesis import GaussianCopulaConfig, GaussianCopulaSynthesizer

df = pd.DataFrame({
    "age": [22, 25, 29, 35, 42],
    "salary": [25000, 35000, 50000, 70000, 90000],
    "department": ["IT", "HR", "IT", "Finance", "HR"],
})

config = GaussianCopulaConfig(num_rows=100, random_seed=42)
result = GaussianCopulaSynthesizer(config).fit_sample(df)
print(result.synthetic_df.head())
print(result.metadata)
```
