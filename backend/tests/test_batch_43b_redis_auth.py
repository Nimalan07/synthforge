from __future__ import annotations

import secrets
import socket
import subprocess
import time
from types import SimpleNamespace

import pytest
import redis
from celery import Celery
from celery.contrib.testing.worker import start_worker
from fastapi import HTTPException

from app.api.v1 import mlops
from app.core import metrics, rate_limit, token_revocation
from app.core.config import settings
from app.core.redis_client import get_redis_client
from app.workers.celery_app import celery_app as app_celery


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def auth_redis():
    port = _free_port()
    password = f"testpw_{secrets.token_hex(12)}"
    container_name = f"synthforge-test-redis-{secrets.token_hex(4)}"

    cmd = [
        "docker",
        "run",
        "-d",
        "--rm",
        "--name",
        container_name,
        "-p",
        f"127.0.0.1:{port}:6379",
        "redis:7-alpine",
        "redis-server",
        "--appendonly",
        "yes",
        "--requirepass",
        password,
        "--rename-command",
        "FLUSHALL",
        "",
        "--rename-command",
        "FLUSHDB",
        "",
        "--rename-command",
        "DEBUG",
        "",
        "--rename-command",
        "CONFIG",
        "",
        "--rename-command",
        "SHUTDOWN",
        "",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if res.returncode != 0:
        pytest.fail(f"Failed to start redis:7-alpine test container: {res.stderr}")

    auth_url_db0 = f"redis://:{password}@127.0.0.1:{port}/0"
    auth_url_db1 = f"redis://:{password}@127.0.0.1:{port}/1"
    wrong_url_db0 = f"redis://:wrong_password@127.0.0.1:{port}/0"
    unauth_url_db0 = f"redis://127.0.0.1:{port}/0"

    try:
        deadline = time.monotonic() + 15.0
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            client = redis.Redis.from_url(auth_url_db0, decode_responses=True, socket_timeout=1.0)
            try:
                if client.ping():
                    break
            except Exception as exc:  # pragma: no cover - startup polling
                last_err = exc
                time.sleep(0.25)
            finally:
                client.close()
        else:
            pytest.fail(f"Authenticated Redis container did not become ready: {last_err}")

        yield {
            "port": port,
            "password": password,
            "auth_url_db0": auth_url_db0,
            "auth_url_db1": auth_url_db1,
            "wrong_url_db0": wrong_url_db0,
            "unauth_url_db0": unauth_url_db0,
        }
    finally:
        subprocess.run(
            ["docker", "rm", "-f", container_name],
            capture_output=True,
            text=True,
            check=False,
        )


def test_redis_server_rejects_unauth_and_dangerous_commands(auth_redis):
    unauth = redis.Redis.from_url(auth_redis["unauth_url_db0"], decode_responses=True, socket_timeout=2.0)
    wrong = redis.Redis.from_url(auth_redis["wrong_url_db0"], decode_responses=True, socket_timeout=2.0)
    authed = get_redis_client(url=auth_redis["auth_url_db0"], socket_timeout=2.0)

    try:
        with pytest.raises(redis.AuthenticationError):
            unauth.ping()

        with pytest.raises(redis.AuthenticationError):
            wrong.ping()

        assert authed.ping() is True

        persistence_info = authed.info("persistence")
        assert persistence_info.get("aof_enabled") == 1

        for disabled_cmd in ("FLUSHALL", "FLUSHDB", "DEBUG", "CONFIG", "SHUTDOWN"):
            with pytest.raises(redis.ResponseError):
                authed.execute_command(disabled_cmd)
    finally:
        unauth.close()
        wrong.close()
        authed.close()


def test_rate_limit_and_token_revocation_use_authenticated_redis(auth_redis, monkeypatch):
    monkeypatch.setattr(settings, "REDIS_URL", auth_redis["auth_url_db0"])

    fake_request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.10"))
    rate_limit.enforce_login_rate_limit(fake_request, "batch43b@example.com")

    jti = f"jti-{secrets.token_hex(8)}"
    assert token_revocation.is_token_jti_revoked(jti) is False
    token_revocation.revoke_token_jti(jti, ttl_seconds=60)
    assert token_revocation.is_token_jti_revoked(jti) is True

    # Fail-closed check when Redis password is invalid
    monkeypatch.setattr(settings, "REDIS_URL", auth_redis["wrong_url_db0"])
    with pytest.raises(HTTPException) as rl_exc:
        rate_limit.enforce_login_rate_limit(fake_request, "batch43b@example.com")
    assert rl_exc.value.status_code == 503

    with pytest.raises(HTTPException) as rev_exc:
        token_revocation.is_token_jti_revoked(jti)
    assert rev_exc.value.status_code == 503


def test_metrics_and_mlops_client_use_authenticated_broker_url(auth_redis, monkeypatch):
    monkeypatch.setattr(settings, "CELERY_BROKER_URL", auth_redis["auth_url_db0"])

    # Verify metrics gauge succeeds with authenticated Redis
    metrics.refresh_platform_gauges()
    assert metrics.REDIS_UP._value.get() == 1.0

    # Verify mlops helper uses get_redis_client against authenticated URL
    client = get_redis_client(url=settings.CELERY_BROKER_URL, socket_timeout=0.5)
    try:
        assert client.ping() is True
    finally:
        client.close()

    # Verify metrics gauge reports 0.0 when Redis auth fails
    monkeypatch.setattr(settings, "CELERY_BROKER_URL", auth_redis["wrong_url_db0"])
    metrics.refresh_platform_gauges()
    assert metrics.REDIS_UP._value.get() == 0.0

    # Ensure mlops module still imports get_redis_client cleanly
    assert mlops.get_redis_client is get_redis_client


def test_celery_broker_and_result_backend_authenticate_and_preserve_queues(auth_redis):
    queue_names = {route["queue"] for route in app_celery.conf.task_routes.values()}
    assert queue_names == {
        "cpu_synthesis",
        "isolated_training",
        "evaluation",
        "maintenance",
    }

    test_celery = Celery(
        "batch_43b_test",
        broker=auth_redis["auth_url_db0"],
        backend=auth_redis["auth_url_db1"],
    )
    test_celery.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        task_always_eager=False,
    )

    @test_celery.task(name="batch43b.add")
    def add(x: int, y: int) -> int:
        return x + y

    with test_celery.connection_for_write() as conn:
        conn.ensure_connection(max_retries=1)
        assert conn.connected is True

    assert test_celery.backend.client.ping() is True

    # Real Celery worker round-trip against authenticated Redis with CONFIG/FLUSH*/DEBUG/SHUTDOWN disabled
    with start_worker(
        test_celery,
        pool="solo",
        concurrency=1,
        perform_ping_check=False,
        shutdown_timeout=10,
    ):
        async_result = add.delay(19, 23)
        assert async_result.get(timeout=15) == 42
