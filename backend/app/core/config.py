import hmac
import ipaddress
from pathlib import Path
from urllib.parse import unquote, urlsplit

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


_DEV_ONLY_PASSWORD = "synthforge_dev_only"


def _validate_production_database_url(db_url: str) -> None:
    try:
        parsed = urlsplit(db_url.strip())
    except ValueError as exc:
        raise ValueError("DATABASE_URL is malformed") from exc
    if not parsed.scheme or not parsed.hostname:
        raise ValueError("DATABASE_URL must include a valid scheme and host")
    raw_password = parsed.password
    password = unquote(raw_password).strip() if raw_password is not None else ""
    if not password:
        raise ValueError(
            "DATABASE_URL must include an explicit password when APP_ENV=production"
        )
    if password == _DEV_ONLY_PASSWORD:
        raise ValueError(
            "DATABASE_URL must not use the development fallback password when APP_ENV=production"
        )


def _validate_production_mlflow_settings(
    tracking_uri: str,
    backend_store_uri: str,
    username: str,
    password: str,
) -> None:
    try:
        parsed_uri = urlsplit(tracking_uri.strip())
    except ValueError as exc:
        raise ValueError("MLFLOW_TRACKING_URI is malformed") from exc
    if parsed_uri.scheme.lower() not in {"http", "https"} or not parsed_uri.hostname:
        raise ValueError(
            "MLFLOW_TRACKING_URI must use http:// or https:// with a valid host when APP_ENV=production"
        )
    if parsed_uri.hostname.lower() in {"localhost", "127.0.0.1"}:
        raise ValueError(
            "MLFLOW_TRACKING_URI cannot target localhost when APP_ENV=production"
        )

    try:
        parsed_store = urlsplit(backend_store_uri.strip())
    except ValueError as exc:
        raise ValueError("MLFLOW_BACKEND_STORE_URI is malformed") from exc
    if parsed_store.scheme.lower() not in {
        "postgresql",
        "postgresql+psycopg",
        "postgresql+psycopg2",
    }:
        raise ValueError(
            "MLFLOW_BACKEND_STORE_URI must use PostgreSQL (never SQLite) when APP_ENV=production"
        )
    if not parsed_store.hostname:
        raise ValueError(
            "MLFLOW_BACKEND_STORE_URI must include a valid host when APP_ENV=production"
        )
    store_pw = unquote(parsed_store.password).strip() if parsed_store.password else ""
    if not store_pw:
        raise ValueError(
            "MLFLOW_BACKEND_STORE_URI must include an explicit password when APP_ENV=production"
        )
    if store_pw == _DEV_ONLY_PASSWORD:
        raise ValueError(
            "MLFLOW_BACKEND_STORE_URI must not use the development fallback password when APP_ENV=production"
        )

    clean_user = username.strip()
    clean_pass = password.strip()
    if not clean_user or not clean_pass:
        raise ValueError(
            "MLFLOW_TRACKING_USERNAME and MLFLOW_TRACKING_PASSWORD must be set when APP_ENV=production"
        )
    if clean_pass == _DEV_ONLY_PASSWORD or clean_user.startswith("CHANGE_ME") or clean_pass.startswith("CHANGE_ME"):
        raise ValueError(
            "MLFLOW_TRACKING_USERNAME and MLFLOW_TRACKING_PASSWORD must not use development or placeholder values when APP_ENV=production"
        )


def _validate_production_redis_url(redis_url: str, field_name: str) -> str:
    try:
        parsed = urlsplit(redis_url.strip())
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"{field_name} is malformed") from exc

    if parsed.scheme.lower() not in {"redis", "rediss"}:
        raise ValueError(f"{field_name} must use the redis:// or rediss:// scheme")
    if not parsed.hostname:
        raise ValueError(f"{field_name} must include a valid host")
    if port is not None and not (1 <= port <= 65535):
        raise ValueError(f"{field_name} port must be between 1 and 65535")

    db_segment = parsed.path.lstrip("/")
    if db_segment and (not db_segment.isdigit() or int(db_segment) < 0):
        raise ValueError(f"{field_name} database index must be a non-negative integer")

    raw_password = parsed.password
    password = unquote(raw_password) if raw_password is not None else ""
    if not password.strip():
        raise ValueError(
            f"{field_name} must include an explicit password when APP_ENV=production"
        )
    if password == _DEV_ONLY_PASSWORD:
        raise ValueError(
            f"{field_name} must not use the development fallback password when APP_ENV=production"
        )
    return password


class Settings(BaseSettings):
    APP_NAME: str = "SYNTHFORGE"
    APP_ENV: str = "development"
    DEMO_MODE: bool = False
    DATABASE_URL: str = (
        "postgresql+psycopg://synthforge:"
        "synthforge_dev_only@localhost:5433/synthforge_db"
    )
    DB_POOL_SIZE: int = 4
    DB_MAX_OVERFLOW: int = 4
    DB_POOL_TIMEOUT: int = 30
    DB_POOL_RECYCLE: int = 1800
    DB_POOL_PRE_PING: bool = True
    DB_USE_NULL_POOL: bool = False
    REDIS_PASSWORD: str | None = None
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_SOCKET_CONNECT_TIMEOUT: float = 2.0
    REDIS_SOCKET_TIMEOUT: float = 2.0
    STORAGE_BACKEND: str = "local"
    STORAGE_PATH: str = "storage"
    SUPABASE_URL: str = ""
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_STORAGE_BUCKET: str = "synthforge-artifacts"
    SUPABASE_STORAGE_TIMEOUT_SECONDS: float = 15.0
    BACKUP_ROOT: str = "backups"
    STORAGE_LOW_DISK_THRESHOLD_BYTES: int = 1073741824
    BACKUP_OVERDUE_SECONDS: int = 93600
    BEAT_MAX_HEARTBEAT_AGE_SECONDS: int = 600
    MAX_UPLOAD_SIZE_MB: int = DEFAULT_MAX_UPLOAD_SIZE_MB
    MAX_DATASET_ROWS: int = DEFAULT_MAX_DATASET_ROWS
    MAX_DATASET_COLUMNS: int = DEFAULT_MAX_DATASET_COLUMNS
    MAX_PARQUET_UNCOMPRESSED_MB: int = DEFAULT_MAX_PARQUET_UNCOMPRESSED_MB
    MAX_DATASET_CELLS: int = DEFAULT_MAX_DATASET_CELLS
    MAX_CSV_FIELD_SIZE_BYTES: int = DEFAULT_MAX_CSV_FIELD_SIZE_BYTES
    DEMO_MAX_UPLOAD_SIZE_MB: int = 3
    DEMO_MAX_DATASET_ROWS: int = 10_000
    DEMO_MAX_DATASET_COLUMNS: int = 50
    DEMO_MAX_SYNTHESIS_ROWS: int = 10_000
    DEMO_MAX_UTILITY_SPLITS: int = 3
    MLFLOW_TRACKING_URI: str = "http://localhost:5000"
    MLFLOW_BACKEND_STORE_URI: str = "sqlite:////mlflow/mlflow.db"
    MLFLOW_EXPERIMENT_NAME: str = "synthforge"
    MLFLOW_TRACKING_USERNAME: str = ""
    MLFLOW_TRACKING_PASSWORD: str = ""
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
    TRUSTED_PROXY_CIDRS: list[str] = []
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
            "DEMO_MAX_UPLOAD_SIZE_MB",
            "DEMO_MAX_DATASET_ROWS",
            "DEMO_MAX_DATASET_COLUMNS",
            "DEMO_MAX_SYNTHESIS_ROWS",
            "DEMO_MAX_UTILITY_SPLITS",
            "DB_POOL_SIZE",
            "DB_POOL_TIMEOUT",
            "STORAGE_LOW_DISK_THRESHOLD_BYTES",
            "BACKUP_OVERDUE_SECONDS",
            "BEAT_MAX_HEARTBEAT_AGE_SECONDS",
        ):
            if getattr(self, limit_name) <= 0:
                raise ValueError(f"{limit_name} must be a positive integer")
        if self.DB_MAX_OVERFLOW < 0:
            raise ValueError("DB_MAX_OVERFLOW must be >= 0")
        if self.DB_POOL_RECYCLE < 0:
            raise ValueError("DB_POOL_RECYCLE must be >= 0")
        if self.REDIS_SOCKET_CONNECT_TIMEOUT <= 0:
            raise ValueError("REDIS_SOCKET_CONNECT_TIMEOUT must be > 0")
        if self.REDIS_SOCKET_TIMEOUT <= 0:
            raise ValueError("REDIS_SOCKET_TIMEOUT must be > 0")
        if self.SUPABASE_STORAGE_TIMEOUT_SECONDS <= 0:
            raise ValueError("SUPABASE_STORAGE_TIMEOUT_SECONDS must be > 0")

        backend = self.STORAGE_BACKEND.strip().lower()
        if backend not in {"local", "supabase"}:
            raise ValueError("STORAGE_BACKEND must be 'local' or 'supabase'")
        if backend == "supabase":
            parsed_sb = urlsplit(self.SUPABASE_URL.strip())
            if parsed_sb.scheme.lower() not in {"http", "https"} or not parsed_sb.hostname:
                raise ValueError(
                    "SUPABASE_URL must be a valid http:// or https:// URL when STORAGE_BACKEND=supabase"
                )
            if not self.SUPABASE_SERVICE_ROLE_KEY.strip():
                raise ValueError(
                    "SUPABASE_SERVICE_ROLE_KEY must be set when STORAGE_BACKEND=supabase"
                )
            if not self.SUPABASE_STORAGE_BUCKET.strip():
                raise ValueError(
                    "SUPABASE_STORAGE_BUCKET must be set when STORAGE_BACKEND=supabase"
                )

        origins = self.normalized_allowed_origins
        if any(origin == "*" for origin in origins):
            raise ValueError(
                "ALLOWED_ORIGINS cannot contain '*' when credentialed CORS is enabled"
            )

        hosts = [host.strip() for host in self.ALLOWED_HOSTS if host and host.strip()]

        parsed_proxy_nets: list[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
        for raw_cidr in self.TRUSTED_PROXY_CIDRS:
            cidr = (raw_cidr or "").strip()
            if not cidr:
                continue
            try:
                net = ipaddress.ip_network(cidr, strict=False)
            except ValueError as exc:
                raise ValueError(
                    "TRUSTED_PROXY_CIDRS must contain valid IP addresses or CIDR ranges"
                ) from exc
            if net.prefixlen == 0:
                raise ValueError(
                    "TRUSTED_PROXY_CIDRS cannot trust wildcard 0.0.0.0/0 or ::/0 networks"
                )
            parsed_proxy_nets.append(net)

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

            if not parsed_proxy_nets:
                raise ValueError(
                    "TRUSTED_PROXY_CIDRS must be explicitly configured when APP_ENV=production"
                )

            if not self.METRICS_AUTH_TOKEN.strip():
                raise ValueError(
                    "METRICS_AUTH_TOKEN must be set when APP_ENV=production"
                )

            _validate_production_database_url(self.DATABASE_URL)
            redis_url_pw = _validate_production_redis_url(self.REDIS_URL, "REDIS_URL")
            if not self.DEMO_MODE:
                _validate_production_mlflow_settings(
                    self.MLFLOW_TRACKING_URI,
                    self.MLFLOW_BACKEND_STORE_URI,
                    self.MLFLOW_TRACKING_USERNAME,
                    self.MLFLOW_TRACKING_PASSWORD,
                )
                broker_url_pw = _validate_production_redis_url(
                    self.CELERY_BROKER_URL, "CELERY_BROKER_URL"
                )
                backend_url_pw = _validate_production_redis_url(
                    self.CELERY_RESULT_BACKEND, "CELERY_RESULT_BACKEND"
                )
                if not (
                    hmac.compare_digest(redis_url_pw, broker_url_pw)
                    and hmac.compare_digest(redis_url_pw, backend_url_pw)
                ):
                    raise ValueError(
                        "REDIS_URL, CELERY_BROKER_URL, and CELERY_RESULT_BACKEND must use the same Redis password when APP_ENV=production"
                    )
            if self.REDIS_PASSWORD is not None:
                if not self.REDIS_PASSWORD.strip():
                    raise ValueError(
                        "REDIS_PASSWORD must not be empty when APP_ENV=production"
                    )
                if self.REDIS_PASSWORD == _DEV_ONLY_PASSWORD:
                    raise ValueError(
                        "REDIS_PASSWORD must not use the development fallback password when APP_ENV=production"
                    )
                if not hmac.compare_digest(self.REDIS_PASSWORD, redis_url_pw):
                    raise ValueError(
                        "REDIS_PASSWORD must match the decoded password in REDIS_URL, CELERY_BROKER_URL, and CELERY_RESULT_BACKEND when APP_ENV=production"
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
