from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    APP_NAME: str = "SYNTHFORGE"
    APP_ENV: str = "development"
    DATABASE_URL: str = (
        "postgresql+psycopg://synthforge:"
        "synthforge_dev_only@localhost:5433/synthforge_db"
    )
    REDIS_URL: str = "redis://localhost:6379/0"
    STORAGE_BACKEND: str = "local"
    STORAGE_PATH: str = "storage"
    MAX_UPLOAD_SIZE_MB: int = 100
    MLFLOW_TRACKING_URI: str = "http://localhost:5000"
    MLFLOW_EXPERIMENT_NAME: str = "synthforge"
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/1"
    CELERY_TASK_SOFT_TIME_LIMIT: int = 1800
    CELERY_TASK_TIME_LIMIT: int = 2100
    CELERY_BROKER_VISIBILITY_TIMEOUT: int = 3600
    CELERY_RESULT_EXPIRES: int = 86400
    CELERY_STALE_JOB_SECONDS: int = 1800
    CELERY_STALE_DP_RESERVATION_SECONDS: int = 1800
    CELERY_MAINTENANCE_INTERVAL_SECONDS: int = 300
    CELERY_MAX_RETRIES: int = 2
    CELERY_RETRY_BACKOFF_BASE_SECONDS: int = 5
    CELERY_RETRY_BACKOFF_MAX_SECONDS: int = 120
    CELERY_CPU_CONCURRENCY: int = 2
    CELERY_ISOLATED_CONCURRENCY: int = 1
    CELERY_EVAL_CONCURRENCY: int = 2
    CELERY_WORKER_POOL: str = "solo"
    JWT_SECRET_KEY: str = "synthforge-dev-jwt-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    @model_validator(mode="after")
    def _validate_celery_timeouts(self) -> "Settings":
        if self.CELERY_TASK_SOFT_TIME_LIMIT <= 0:
            raise ValueError("CELERY_TASK_SOFT_TIME_LIMIT must be > 0")
        if self.CELERY_TASK_TIME_LIMIT <= self.CELERY_TASK_SOFT_TIME_LIMIT:
            raise ValueError(
                "CELERY_TASK_TIME_LIMIT must exceed CELERY_TASK_SOFT_TIME_LIMIT"
            )
        if self.CELERY_BROKER_VISIBILITY_TIMEOUT <= self.CELERY_TASK_TIME_LIMIT:
            raise ValueError(
                "CELERY_BROKER_VISIBILITY_TIMEOUT must exceed CELERY_TASK_TIME_LIMIT"
            )
        return self

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
