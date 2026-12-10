from pathlib import Path
from urllib.parse import urlsplit

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from synthforge_engine.ingestion.limits import (
    DEFAULT_MAX_CSV_FIELD_SIZE_BYTES,
    DEFAULT_MAX_DATASET_CELLS,
    DEFAULT_MAX_DATASET_COLUMNS,
    DEFAULT_MAX_DATASET_ROWS,
    DEFAULT_MAX_PARQUET_UNCOMPRESSED_MB,
    DEFAULT_MAX_UPLOAD_SIZE_MB,
)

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
    MAX_UPLOAD_SIZE_MB: int = DEFAULT_MAX_UPLOAD_SIZE_MB
    MAX_DATASET_ROWS: int = DEFAULT_MAX_DATASET_ROWS
    MAX_DATASET_COLUMNS: int = DEFAULT_MAX_DATASET_COLUMNS
    MAX_PARQUET_UNCOMPRESSED_MB: int = DEFAULT_MAX_PARQUET_UNCOMPRESSED_MB
    MAX_DATASET_CELLS: int = DEFAULT_MAX_DATASET_CELLS
    MAX_CSV_FIELD_SIZE_BYTES: int = DEFAULT_MAX_CSV_FIELD_SIZE_BYTES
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
    AUTH_RATE_LIMIT_ENABLED: bool = True
    AUTH_LOGIN_IP_MAX_ATTEMPTS: int = 20
    AUTH_LOGIN_IP_WINDOW_SECONDS: int = 300
    AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS: int = 10
    AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS: int = 300
    AUTH_REGISTER_IP_MAX_ATTEMPTS: int = 10
    AUTH_REGISTER_IP_WINDOW_SECONDS: int = 900
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]
    ALLOWED_HOSTS: list[str] = [
        "localhost",
        "127.0.0.1",
        "testserver",
        "host.docker.internal",
    ]
    METRICS_AUTH_TOKEN: str = ""

    @property
    def normalized_allowed_origins(self) -> list[str]:
        return [
            origin.strip().rstrip("/")
            for origin in self.ALLOWED_ORIGINS
            if origin and origin.strip()
        ]

    @model_validator(mode="after")
    def _validate_security_settings(self) -> "Settings":
        for limit_name in (
            "MAX_UPLOAD_SIZE_MB",
            "MAX_DATASET_ROWS",
            "MAX_DATASET_COLUMNS",
            "MAX_PARQUET_UNCOMPRESSED_MB",
            "MAX_DATASET_CELLS",
            "MAX_CSV_FIELD_SIZE_BYTES",
        ):
            if getattr(self, limit_name) <= 0:
                raise ValueError(f"{limit_name} must be a positive integer")

        origins = self.normalized_allowed_origins
        if any(origin == "*" for origin in origins):
            raise ValueError(
                "ALLOWED_ORIGINS cannot contain '*' when credentialed CORS is enabled"
            )

        hosts = [host.strip() for host in self.ALLOWED_HOSTS if host and host.strip()]

        if self.APP_ENV.strip().lower() == "production":
            secret = self.JWT_SECRET_KEY.strip()
            if (
                not secret
                or secret == "synthforge-dev-jwt-secret-change-in-production"
            ):
                raise ValueError(
                    "JWT_SECRET_KEY must be set to a strong non-default secret when APP_ENV=production"
                )
            if len(secret) < 32:
                raise ValueError(
                    "JWT_SECRET_KEY must be at least 32 characters long when APP_ENV=production"
                )

            dev_only_hosts = {
                "localhost",
                "127.0.0.1",
                "testserver",
                "host.docker.internal",
            }
            if (
                not hosts
                or any(h == "*" for h in hosts)
                or any(h.lower() == "testserver" for h in hosts)
                or all(h.lower() in dev_only_hosts for h in hosts)
            ):
                raise ValueError(
                    "ALLOWED_HOSTS must contain explicit non-development hostnames when APP_ENV=production"
                )

            if not self.METRICS_AUTH_TOKEN.strip():
                raise ValueError(
                    "METRICS_AUTH_TOKEN must be set when APP_ENV=production"
                )

            if not origins:
                raise ValueError(
                    "ALLOWED_ORIGINS must be configured when APP_ENV=production"
                )
            if all(
                (urlsplit(o).hostname or "").lower() in {"localhost", "127.0.0.1"}
                for o in origins
            ):
                raise ValueError(
                    "ALLOWED_ORIGINS cannot fall back to localhost-only origins when APP_ENV=production"
                )
        return self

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
