from typing import TYPE_CHECKING, Any

from synthforge_engine.synthesis._deep_tabular import BaseDeepTabularSynthesizer
from synthforge_engine.synthesis.schemas import TVAEConfig

if TYPE_CHECKING:
    from ctgan import TVAE


class TVAESynthesizer(BaseDeepTabularSynthesizer):
    """Adapter for the standalone TVAE generator behind SYNTHFORGE's BaseSynthesizer."""

    algorithm_name = "tvae"
    privacy_notice = "TVAE does not provide differential privacy."

    def __init__(self, config: TVAEConfig | None = None) -> None:
        super().__init__(config or TVAEConfig())

    def _create_model(self) -> "TVAE":
        from ctgan import TVAE

        return TVAE(
            epochs=self.config.epochs,
            batch_size=self.config.batch_size,
            loss_factor=self.config.loss_factor,
            enable_gpu=self.config.enable_gpu,
            verbose=False,
        )

    def _model_metadata(self) -> dict[str, Any]:
        return {
            "epochs": self.config.epochs,
            "batch_size": self.config.batch_size,
            "loss_factor": self.config.loss_factor,
            "enable_gpu": self.config.enable_gpu,
        }
