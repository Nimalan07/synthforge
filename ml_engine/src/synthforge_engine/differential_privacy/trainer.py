from typing import Any

import numpy as np
import torch
from opacus import PrivacyEngine
from torch.utils.data import DataLoader, TensorDataset

from synthforge_engine.differential_privacy.accountant import (
    build_accountant_report,
)
from synthforge_engine.differential_privacy.models import TabularVAE, vae_loss
from synthforge_engine.differential_privacy.schemas import DPConfig


def train_dp_vae(
    encoded_data: np.ndarray,
    config: DPConfig,
) -> tuple[TabularVAE, dict[str, Any]]:
    """Train a TabularVAE with DP-SGD via Opacus PrivacyEngine."""
    torch.manual_seed(config.random_seed)
    device = torch.device("cpu")

    tensor_x = torch.tensor(encoded_data, dtype=torch.float32)
    dataset = TensorDataset(tensor_x)
    effective_batch = min(config.batch_size, len(dataset))
    loader = DataLoader(dataset, batch_size=effective_batch, shuffle=True)

    model = TabularVAE(
        input_dim=encoded_data.shape[1],
        hidden_dim=64,
        latent_dim=config.latent_dim,
    ).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=config.learning_rate)

    privacy_engine = PrivacyEngine(secure_mode=config.secure_mode)
    model, optimizer, private_loader = privacy_engine.make_private_with_epsilon(
        module=model,
        optimizer=optimizer,
        data_loader=loader,
        target_epsilon=config.target_epsilon,
        target_delta=config.delta,
        epochs=config.epochs,
        max_grad_norm=config.max_grad_norm,
    )

    training_steps = 0
    model.train()
    for _ in range(config.epochs):
        for (batch_x,) in private_loader:
            if len(batch_x) == 0:
                continue
            optimizer.zero_grad()
            recon, mu, logvar = model(batch_x.to(device))
            loss = vae_loss(recon, batch_x.to(device), mu, logvar)
            loss.backward()
            optimizer.step()
            training_steps += 1

    noise_multiplier = float(getattr(optimizer, "noise_multiplier", 0.0))
    sample_rate = float(effective_batch) / float(len(dataset))
    accountant_report = build_accountant_report(
        privacy_engine=privacy_engine,
        target_epsilon=config.target_epsilon,
        delta=config.delta,
        noise_multiplier=noise_multiplier,
        max_grad_norm=config.max_grad_norm,
        sample_rate=sample_rate,
        epochs=config.epochs,
        training_steps=training_steps,
        secure_rng=config.secure_mode,
    )

    if accountant_report["budget_exceeded"]:
        raise ValueError(
            f"Privacy budget exceeded: achieved epsilon {accountant_report['epsilon']} > target {config.target_epsilon}"
        )

    # Unwrap Opacus GradSampleModule for clean inference
    raw_model = model._module if hasattr(model, "_module") else model
    return raw_model, accountant_report
