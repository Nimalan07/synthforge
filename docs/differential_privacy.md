# Differential Privacy Prototype (DP-VAE + Opacus)

## Privacy Guarantee & Unit

- **Definition**: Record-level (add/remove one record) \((\varepsilon, \delta)\)-differential privacy via Opacus DP-SGD (`PrivacyEngine.make_private_with_epsilon`).
- **Privacy Accountant**: Tracks actual achieved \(\varepsilon\), configured \(\delta\), calibrated `noise_multiplier`, `max_grad_norm`, `sample_rate`, and `training_steps`. Runs exceeding `target_epsilon` are rejected.

## Privacy-Aware Preprocessing

- Ordinary dataset-derived `mean`, `std`, `min`, `max`, or category vocabularies leak private information if unaccounted.
- `DPTabularPreprocessor` requires public/data-independent `numerical_bounds` and `categorical_vocabularies` (falling back only to fixed data-independent bounds `[0, 100000]` for numerical columns when omitted).

## Current Limitations (`experimental` status)

- On Windows + Python 3.13 + PyTorch 2.15, `torchcsprng` is not installed, so Opacus runs with `secure_mode=False` and runs are explicitly tagged `dp_status="experimental"` rather than `dp_verified`.
- Existing generators (**Gaussian Copula**, **CTGAN**, **TVAE**) remain **non-DP**.
