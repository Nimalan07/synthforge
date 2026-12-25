from types import SimpleNamespace

from fastapi import HTTPException
import pytest
import redis
from redis.connection import SSLConnection

from app.core import rate_limit, token_revocation
from app.core.config import Settings, settings
from app.core.redis_client import clear_redis_client_cache, get_redis_client


def _prod_kwargs(**overrides):
    base = {
        "_env_file": None,
        "APP_ENV": "production",
        "JWT_SECRET_KEY": "A" * 32,
        "DATABASE_URL": "postgresql+psycopg://u:StrongProdPw!@db.example.com:5432/synthforge",
        "REDIS_URL": "rediss://default:UpstashSecretPw99!@demo-redis.upstash.io:6379/0",
        "CELERY_BROKER_URL": "rediss://default:UpstashSecretPw99!@demo-redis.upstash.io:6379/0",
        "CELERY_RESULT_BACKEND": "rediss://default:UpstashSecretPw99!@demo-redis.upstash.io:6379/1",
        "MLFLOW_TRACKING_URI": "https://mlflow.example.com",
        "MLFLOW_BACKEND_STORE_URI": "postgresql+psycopg://u:StrongMlfPw!@db.example.com:5432/mlflow",
        "MLFLOW_TRACKING_USERNAME": "mlflow_prod",
        "MLFLOW_TRACKING_PASSWORD": "StrongMlfUserPw!",
        "ALLOWED_HOSTS": ["api.example.com"],
        "ALLOWED_ORIGINS": ["https://app.example.com"],
        "TRUSTED_PROXY_CIDRS": ["10.0.0.0/8"],
        "METRICS_AUTH_TOKEN": "metrics_prod_token_12345",
    }
    base.update(overrides)
    return base


def test_upstash_rediss_url_accepted_and_uses_tls_with_timeouts(monkeypatch):
    clear_redis_client_cache()
    upstash_url = "rediss://default:UpstashSecretPw99!@demo-redis.upstash.io:6379/0"
    prod = Settings(**_prod_kwargs(REDIS_URL=upstash_url))
    assert prod.REDIS_URL == upstash_url
    assert prod.REDIS_SOCKET_CONNECT_TIMEOUT == 2.0
    assert prod.REDIS_SOCKET_TIMEOUT == 2.0

    monkeypatch.setattr(settings, "REDIS_URL", upstash_url)
    monkeypatch.setattr(settings, "REDIS_SOCKET_CONNECT_TIMEOUT", 2.0)
    monkeypatch.setattr(settings, "REDIS_SOCKET_TIMEOUT", 2.0)

    client1 = get_redis_client()
    client2 = get_redis_client()
    try:
        assert client1 is client2
        assert client1.connection_pool.connection_class is SSLConnection
        kwargs = client1.connection_pool.connection_kwargs
        assert kwargs["socket_connect_timeout"] == 2.0
        assert kwargs["socket_timeout"] == 2.0
    finally:
        clear_redis_client_cache()


def test_explicit_timeout_override_and_local_redis_preserved(monkeypatch):
    clear_redis_client_cache()
    monkeypatch.setattr(settings, "REDIS_URL", "redis://localhost:6379/0")
    monkeypatch.setattr(settings, "REDIS_SOCKET_CONNECT_TIMEOUT", 1.5)
    monkeypatch.setattr(settings, "REDIS_SOCKET_TIMEOUT", 2.5)

    default_client = get_redis_client()
    short_client = get_redis_client(socket_timeout=0.5)
    try:
        assert default_client is not short_client
        assert default_client.connection_pool.connection_kwargs["socket_connect_timeout"] == 1.5
        assert default_client.connection_pool.connection_kwargs["socket_timeout"] == 2.5
        assert short_client.connection_pool.connection_kwargs["socket_connect_timeout"] == 0.5
        assert short_client.connection_pool.connection_kwargs["socket_timeout"] == 0.5
    finally:
        clear_redis_client_cache()


def test_invalid_production_redis_config_and_timeouts_rejected_without_secret_leak():
    secret = "SuperSecretRedisToken123!"
    with pytest.raises(ValueError) as exc_info:
        Settings(**_prod_kwargs(REDIS_URL=f"redis://:{secret}@localhost:6379/0", REDIS_PASSWORD="wrong"))
    assert secret not in str(exc_info.value)

    with pytest.raises(ValueError):
        Settings(**_prod_kwargs(REDIS_URL="redis://localhost:6379/0"))

    with pytest.raises(ValueError):
        Settings(**_prod_kwargs(REDIS_SOCKET_CONNECT_TIMEOUT=0))

    with pytest.raises(ValueError):
        Settings(**_prod_kwargs(REDIS_SOCKET_TIMEOUT=-1))


@pytest.mark.parametrize(
    "exc_cls",
    [redis.TimeoutError, redis.ConnectionError],
)
def test_rate_limit_fails_closed_503_on_redis_timeout_or_connection_error(monkeypatch, exc_cls):
    class _FailingRedis:
        def eval(self, *_args, **_kwargs):
            raise exc_cls("rediss://default:SuperSecret@demo-redis.upstash.io:6379")

    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(rate_limit, "get_redis_client", lambda: _FailingRedis())

    dummy_request = SimpleNamespace(
        headers={},
        client=SimpleNamespace(host="203.0.113.10"),
    )
    with pytest.raises(HTTPException) as exc_info:
        rate_limit.enforce_login_rate_limit(dummy_request, "user@example.com")
    assert exc_info.value.status_code == 503
    assert "SuperSecret" not in exc_info.value.detail
    assert "upstash.io" not in exc_info.value.detail


@pytest.mark.parametrize(
    "exc_cls",
    [redis.TimeoutError, redis.ConnectionError],
)
def test_token_revocation_fails_closed_503_on_redis_timeout_or_connection_error(monkeypatch, exc_cls):
    class _FailingRedis:
        def set(self, *_args, **_kwargs):
            raise exc_cls("rediss://default:SuperSecret@demo-redis.upstash.io:6379")

        def exists(self, *_args, **_kwargs):
            raise exc_cls("rediss://default:SuperSecret@demo-redis.upstash.io:6379")

    monkeypatch.setattr(token_revocation, "get_redis_client", lambda: _FailingRedis())

    with pytest.raises(HTTPException) as rev_exc:
        token_revocation.revoke_token_jti("jti-123", 60)
    assert rev_exc.value.status_code == 503
    assert "SuperSecret" not in rev_exc.value.detail

    with pytest.raises(HTTPException) as chk_exc:
        token_revocation.is_token_jti_revoked("jti-123")
    assert chk_exc.value.status_code == 503
    assert "SuperSecret" not in chk_exc.value.detail
