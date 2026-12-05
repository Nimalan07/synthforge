# ML Pipeline

## Generators

1. **Gaussian Copula** (`gaussian_copula`): Models marginal distributions and Gaussian correlation structure. Fast statistical baseline (`~0.1s` for 10K rows). Not differentially private.
2. **CTGAN** (`ctgan`): Conditional Tabular GAN for mixed continuous/categorical tabular distributions. Not differentially private.
3. **TVAE** (`tvae`): Tabular Variational Autoencoder learning a latent representation. Not differentially private.
4. **DP-VAE** (`dp_vae`, **Experimental**): Tabular VAE trained with Opacus `1.6.0` DP-SGD (`PrivacyEngine`), per-sample gradient clipping, Gaussian noise, and RDP privacy accounting.

## Evaluation Dimensions

- **Statistical Fidelity**: Numerical KS & Wasserstein similarity, categorical TVD & category coverage, correlation difference, and missingness preservation (`0–100` score).
- **Downstream ML Utility**: TSTR (Train on Synthetic, Test on Real) vs TRTR (Train on Real, Test on Real) for classification (`accuracy`, `precision`, `recall`, `f1`, `roc_auc`) and regression (`mae`, `rmse`, `r2`).
- **Empirical Privacy Risk**: Membership Inference Attack (MIA ROC-AUC, accuracy, advantage), Nearest-Neighbor Distance-to-Closest-Record (exact/close match rates, DCR), and Attribute Inference.

## Experiment Tracking

- MLflow (`http://localhost:5000`) logs generator hyperparameters, evaluation metrics, duration, and DP accountant metadata without ever logging raw dataset rows or PII.
