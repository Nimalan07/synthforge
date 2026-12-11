from pydantic import ValidationError
import pytest

from app.core.config import Settings


def _valid_prod_kwargs(**overrides) -> dict:
    base = {
        "APP_ENV": "production",
        "JWT_SECRET_KEY": "ProdJwtSecret_AtLeast32CharsLong_XYZ!",
        "DATABASE_URL": "postgresql+psycopg://synthforge_prod:StrongPgPass123!@postgres:5432/synthforge_db",
        "REDIS_PASSWORD": "StrongRedisPass123!",
        "REDIS_URL": "redis://:StrongRedisPass123!@redis:6379/0",
        "CELERY_BROKER_URL": "redis://:StrongRedisPass123!@redis:6379/0",
        "CELERY_RESULT_BACKEND": "redis://:StrongRedisPass123!@redis:6379/1",
        "MLFLOW_TRACKING_URI": "http://mlflow:5000",
        "MLFLOW_BACKEND_STORE_URI": "postgresql+psycopg2://mlflow:StrongMlflowPg123!@postgres:5432/mlflow_db",
        "MLFLOW_TRACKING_USERNAME": "synthforge_mlflow_svc",
        "MLFLOW_TRACKING_PASSWORD": "StrongMlflowPass123!",
        "ALLOWED_HOSTS": ["api.synthforge.io"],
        "ALLOWED_ORIGINS": ["https://app.synthforge.io"],
        "TRUSTED_PROXY_CIDRS": ["172.16.0.0/12"],
        "METRICS_AUTH_TOKEN": "StrongMetricsToken_123456",
    }
    base.update(overrides)
    return base


def test_prod_rejects_missing_and_dev_postgres_password():
    with pytest.raises(ValidationError) as exc_missing:
        Settings(
            **_valid_prod_kwargs(
                DATABASE_URL="postgresql+psycopg://synthforge_prod@postgres:5432/synthforge_db"
            )
        )
    assert "explicit password" in exc_missing.value.errors()[0]["msg"]

    dev_pw = "synthforge_dev_only"
    with pytest.raises(ValidationError) as exc_dev:
        Settings(
            **_valid_prod_kwargs(
                DATABASE_URL=f"postgresql+psycopg://synthforge:{dev_pw}@postgres:5432/synthforge_db"
            )
        )
    msg = exc_dev.value.errors()[0]["msg"]
    assert "development fallback password" in msg
    assert dev_pw not in msg


def test_prod_rejects_unauthenticated_and_malformed_redis_urls():
    # Unauthenticated REDIS_URL, CELERY_BROKER_URL, CELERY_RESULT_BACKEND
    for field in ("REDIS_URL", "CELERY_BROKER_URL", "CELERY_RESULT_BACKEND"):
        with pytest.raises(ValidationError) as exc_unauth:
            Settings(**_valid_prod_kwargs(**{field: "redis://redis:6379/0"}))
        assert field in exc_unauth.value.errors()[0]["msg"]

    # Dev fallback password in Redis URL
    with pytest.raises(ValidationError) as exc_dev_redis:
        Settings(
            **_valid_prod_kwargs(
                REDIS_URL="redis://:synthforge_dev_only@redis:6379/0"
            )
        )
    assert "synthforge_dev_only" not in exc_dev_redis.value.errors()[0]["msg"]

    # Malformed Redis URLs: invalid scheme, missing host, invalid port, non-int db index
    for bad_url in (
        "http://:secret@redis:6379/0",
        "redis://:secret@/0",
        "redis://:secret@redis:99999/0",
        "redis://:secret@redis:6379/notanint",
    ):
        with pytest.raises(ValidationError) as exc_bad:
            Settings(**_valid_prod_kwargs(REDIS_URL=bad_url))
        assert "secret" not in exc_bad.value.errors()[0]["msg"]


def test_prod_accepts_authenticated_and_url_encoded_redis_urls():
    # Standard authenticated URL and TLS rediss://
    s1 = Settings(**_valid_prod_kwargs(REDIS_URL="rediss://:StrongRedisPass123!@redis:6380/0"))
    assert s1.APP_ENV == "production"

    # URL-encoded special characters in password (e.g. p@ss:123/ -> p%40ss%3A123%2F)
    s2 = Settings(
        **_valid_prod_kwargs(
            REDIS_PASSWORD="p@ss:123/",
            REDIS_URL="redis://:p%40ss%3A123%2F@redis:6379/0",
            CELERY_BROKER_URL="redis://:p%40ss%3A123%2F@redis:6379/0",
            CELERY_RESULT_BACKEND="redis://:p%40ss%3A123%2F@redis:6379/1",
        )
    )
    assert s2.REDIS_URL.startswith("redis://:")


def test_prod_rejects_mismatched_or_empty_redis_credentials_without_leaks():
    # Mismatched REDIS_PASSWORD vs URLs
    with pytest.raises(ValidationError) as exc_pw:
        Settings(**_valid_prod_kwargs(REDIS_PASSWORD="DifferentSecretValue!"))
    msg_pw = exc_pw.value.errors()[0]["msg"]
    assert "REDIS_PASSWORD must match" in msg_pw
    assert "DifferentSecretValue!" not in msg_pw
    assert "StrongRedisPass123!" not in msg_pw

    # Mismatched CELERY_BROKER_URL password
    with pytest.raises(ValidationError) as exc_broker:
        Settings(
            **_valid_prod_kwargs(
                CELERY_BROKER_URL="redis://:WrongBrokerPass!@redis:6379/0"
            )
        )
    msg_broker = exc_broker.value.errors()[0]["msg"]
    assert "must use the same Redis password" in msg_broker
    assert "WrongBrokerPass!" not in msg_broker
    assert "redis://:" not in msg_broker

    # Mismatched CELERY_RESULT_BACKEND password
    with pytest.raises(ValidationError) as exc_backend:
        Settings(
            **_valid_prod_kwargs(
                CELERY_RESULT_BACKEND="redis://:WrongBackendPass!@redis:6379/1"
            )
        )
    msg_backend = exc_backend.value.errors()[0]["msg"]
    assert "must use the same Redis password" in msg_backend
    assert "WrongBackendPass!" not in msg_backend
    assert "redis://:" not in msg_backend

    # Empty REDIS_PASSWORD when explicitly provided in production
    with pytest.raises(ValidationError) as exc_empty:
        Settings(**_valid_prod_kwargs(REDIS_PASSWORD=""))
    assert "REDIS_PASSWORD must not be empty" in exc_empty.value.errors()[0]["msg"]


def test_prod_rejects_missing_security_variables_without_secret_leaks():
    for field, bad_val in (
        ("JWT_SECRET_KEY", "short"),
        ("ALLOWED_HOSTS", []),
        ("ALLOWED_ORIGINS", []),
        ("METRICS_AUTH_TOKEN", ""),
    ):
        with pytest.raises(ValidationError) as exc:
            Settings(**_valid_prod_kwargs(**{field: bad_val}))
        assert "short" not in exc.value.errors()[0]["msg"]


def test_dev_configuration_continues_to_work_without_redis_auth():
    dev = Settings(
        APP_ENV="development",
        REDIS_URL="redis://localhost:6379/0",
        CELERY_BROKER_URL="redis://localhost:6379/0",
        CELERY_RESULT_BACKEND="redis://localhost:6379/1",
    )
    assert dev.APP_ENV == "development"
