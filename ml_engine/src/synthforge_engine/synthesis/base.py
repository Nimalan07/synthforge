from abc import ABC, abstractmethod

import pandas as pd

from synthforge_engine.synthesis.schemas import SynthesisResult


class BaseSynthesizer(ABC):
    """Common interface for all SYNTHFORGE tabular data synthesizers."""

    @abstractmethod
    def fit(self, df: pd.DataFrame) -> "BaseSynthesizer":
        """Learn the statistical distribution of the input DataFrame."""

    @abstractmethod
    def sample(self, num_rows: int) -> pd.DataFrame:
        """Generate synthetic rows from the fitted model."""

    @abstractmethod
    def fit_sample(
        self,
        df: pd.DataFrame,
        num_rows: int | None = None,
    ) -> SynthesisResult:
        """Fit on df and return generated rows with metadata."""
