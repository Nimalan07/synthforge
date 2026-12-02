from pathlib import Path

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

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
