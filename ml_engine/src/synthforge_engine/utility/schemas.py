from dataclasses import dataclass


@dataclass
class UtilityConfig:
    target_column: str
    task_type: str = "auto"  # "auto" | "classification" | "regression"
    test_size: float = 0.2
    random_seed: int = 42
    model_family: str = "random_forest"  # "random_forest" | "linear"

    def __post_init__(self) -> None:
        if not self.target_column or not self.target_column.strip():
            raise ValueError("target_column is required")
        self.target_column = self.target_column.strip()
        self.task_type = self.task_type.lower()
        if self.task_type not in {"auto", "classification", "regression"}:
            raise ValueError(f"Unsupported task_type: {self.task_type}")
        if not (0.05 <= self.test_size <= 0.5):
            raise ValueError("test_size must be between 0.05 and 0.5")
        self.model_family = self.model_family.lower()
        if self.model_family not in {"random_forest", "linear"}:
            raise ValueError(f"Unsupported model_family: {self.model_family}")
