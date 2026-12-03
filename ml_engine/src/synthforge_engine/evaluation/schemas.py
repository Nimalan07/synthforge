from dataclasses import dataclass, field


@dataclass
class FidelityWeights:
    numerical: float = 0.40
    categorical: float = 0.30
    correlation: float = 0.20
    missingness: float = 0.10

    def __post_init__(self) -> None:
        vals = [self.numerical, self.categorical, self.correlation, self.missingness]
        if any(v < 0 for v in vals):
            raise ValueError("Fidelity weights must be non-negative")
        if sum(vals) <= 0:
            raise ValueError("Sum of fidelity weights must be positive")


@dataclass
class EvaluationConfig:
    weights: FidelityWeights = field(default_factory=FidelityWeights)
    min_sample_size: int = 10
