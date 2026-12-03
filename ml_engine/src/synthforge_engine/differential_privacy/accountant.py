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
) -> dict[str, Any]:
    """Extract actual achieved epsilon and accounting metadata from Opacus."""
    achieved_epsilon = float(privacy_engine.get_epsilon(delta=delta))
    budget_exceeded = achieved_epsilon > target_epsilon * 1.01

    if budget_exceeded:
        dp_status = "budget_exceeded"
    elif secure_rng:
        dp_status = "dp_verified"
    else:
        dp_status = "experimental"

    return {
        "epsilon": round(achieved_epsilon, 6),
        "target_epsilon": float(target_epsilon),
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
        "budget_exceeded": bool(budget_exceeded),
        "dp_status": dp_status,
    }
