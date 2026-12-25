from typing import Any

from synthforge_engine.differential_privacy.schemas import (
    DPConfig,
    DPSynthesisResult,
)


def __getattr__(name: str) -> Any:
    if name in ("DPVAESynthesizer", "run_dp_synthesis_file"):
        from synthforge_engine.differential_privacy import synthesizer

        return getattr(synthesizer, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "DPConfig",
    "DPSynthesisResult",
    "DPVAESynthesizer",
    "run_dp_synthesis_file",
]
