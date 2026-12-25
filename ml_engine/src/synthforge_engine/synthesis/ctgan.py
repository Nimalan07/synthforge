from typing import TYPE_CHECKING, Any

from synthforge_engine.synthesis._deep_tabular import BaseDeepTabularSynthesizer
from synthforge_engine.synthesis.schemas import CTGANConfig

if TYPE_CHECKING:
    from ctgan import CTGAN


class CTGANSynthesizer(BaseDeepTabularSynthesizer):
    """Adapter for the standalone CTGAN generator behind SYNTHFORGE's BaseSynthesizer."""

    algorithm_name = "ctgan"
    privacy_notice = "CTGAN does not provide differential privacy."

    def __init__(self, config: CTGANConfig | None = None) -> None:
        super().__init__(config or CTGANConfig())

    def _create_model(self) -> "CTGAN":
        from ctgan import CTGAN

        return CTGAN(
            epochs=self.config.epochs,
            batch_size=self.config.batch_size,
            pac=self.config.pac,
            enable_gpu=self.config.enable_gpu,
            verbose=False,
        )

    def _model_metadata(self) -> dict[str, Any]:
        return {
            "epochs": self.config.epochs,
            "batch_size": self.config.batch_size,
            "pac": self.config.pac,
            "enable_gpu": self.config.enable_gpu,
        }
