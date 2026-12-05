# Differential Privacy Boundaries & Assumptions

## Standard Generators vs. DP-VAE

- **Gaussian Copula, CTGAN, and TVAE** are **not** differentially private and never receive a DP verification label.
- **DP-VAE** (`dp_vae`) is an **experimental** Tabular VAE trained with Opacus `1.6.0` DP-SGD (`PrivacyEngine`).

## Safeguards & Assumptions

1. **DP-SGD & Accountant**: Per-sample gradient clipping (`max_grad_norm`), calibrated Gaussian noise (`noise_multiplier`), Poisson/uniform-with-replacement sampling (`DPDataLoader`), and RDP privacy accounting (`achieved_epsilon = privacy_engine.get_epsilon(delta)`).
2. **Delta Check**: `DPVAESynthesizer.fit()` rejects `delta >= 1 / N`. Note: `delta < 1/N` is a minimum sanity bound, not a universal sufficiency proof.
3. **Preprocessing**: Numerical bounds use public `numerical_bounds` (`low < high`) or `DEFAULT_PUBLIC_BOUNDS` `[0, 100000]`. Categorical columns require explicit `categorical_vocabularies` to prevent private vocabulary leakage.
4. **Schema Detection Limitation**: `detect_schema(df)` inspects input column types; for strict end-to-end DP, pre-specify explicit bounds and vocabularies for all non-identifier columns.
5. **Secure RNG**: `dp_status` remains `"experimental"` when `secure_mode=False`. Only `"dp_verified"` when `secure_rng=True` and `not budget_exceeded` — and even then, production DP claims require independent review of preprocessing, hyperparameter selection, and repeated releases.
