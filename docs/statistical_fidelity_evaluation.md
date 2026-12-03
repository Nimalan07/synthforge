# Statistical Fidelity Evaluation

## Dimensions

1. **Numerical Distribution Similarity (`0.40` default weight)**:
   - **KS Statistic**: `D = sup_x |F_real(x) - F_syn(x)|`, similarity `S_KS = 1 - D`. Note that KS p-values are sample-size sensitive and are reported for reference only—not as proof of distributional identity.
   - **Wasserstein Distance**: Normalized by the real column's IQR (falling back to standard deviation or `1.0` for constant columns), converted to `1 / (1 + normalized_wasserstein)`.
   - Reports mean and standard deviation differences per column.
2. **Categorical Distribution Similarity (`0.30` default weight)**:
   - **Total Variation Distance (TVD)**: `0.5 * sum(|P_i - Q_i|)`, similarity `1 - TVD`.
   - Tracks `category_coverage`, `missing_categories`, and `unseen_categories`.
3. **Correlation Preservation (`0.20` default weight)**:
   - Pairwise Pearson correlation differences across numerical columns (excluding diagonal entries): `1 - mean(|R_ij - S_ij|) / 2`.
4. **Missingness Similarity (`0.10` default weight)**:
   - Compares column-level missing-value percentages between real and synthetic datasets.
5. **Schema Compatibility**:
   - Validates matching column names and compatible types before computing metrics; skips empty/incompatible columns and emits warnings.

## Weight Renormalization & Limitations

- When a component is not applicable (e.g., no categorical columns or fewer than 2 numerical columns), its weight is excluded and remaining weights are renormalized to sum to `1.0`.
- **Important**: High statistical fidelity does **not** establish privacy protection. Fidelity, downstream utility, and privacy risk must be evaluated independently.
