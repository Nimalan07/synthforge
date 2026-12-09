from typing import Any

from opacus import PrivacyEngine


def build_accountant_report(
    privacy_engine: PrivacyEngine,
    target_epsilon: float,
    delta: float,
    noise_multiplier: float,
    max_grad_norm: float,
    sample_rate: float,
    epochs: int,
    training_steps: int,
    secure_rng: bool,
    epsilon_tolerance: float = 1e-6,
    noise_seed_source: str = "secrets_prng",
) -> dict[str, Any]:
    """Extract actual achieved epsilon and accounting metadata from Opacus."""
    if training_steps <= 0:
        raise ValueError("Cannot compute privacy report for zero optimizer steps")

    try:
        achieved_epsilon = float(privacy_engine.get_epsilon(delta=delta))
    except Exception as exc:
        raise ValueError(f"Privacy accountant failed to compute epsilon: {exc}") from exc

    budget_exceeded = achieved_epsilon > (target_epsilon + epsilon_tolerance)

    if budget_exceeded:
        dp_status = "budget_exceeded"
    elif secure_rng:
        dp_status = "secure_rng_unaudited"
    else:
        dp_status = "experimental"

    return {
        "epsilon": round(achieved_epsilon, 6),
        "target_epsilon": float(target_epsilon),
        "epsilon_tolerance": float(epsilon_tolerance),
        "delta": float(delta),
        "noise_multiplier": round(float(noise_multiplier), 6),
        "max_grad_norm": float(max_grad_norm),
        "sample_rate": round(float(sample_rate), 6),
        "epochs": int(epochs),
        "training_steps": int(training_steps),
        "accountant_type": getattr(privacy_engine.accountant, "mechanism", lambda: "rdp")(),
        "adjacency": "add_remove_one",
        "privacy_unit": "one_record",
        "secure_rng": bool(secure_rng),
        "noise_seed_source": noise_seed_source,
        "budget_exceeded": bool(budget_exceeded),
        "dp_status": dp_status,
    }
