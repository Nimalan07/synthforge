from __future__ import annotations

from pathlib import Path
import subprocess
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import ValidationError
import pytest

from app.core import rate_limit
from app.core.config import Settings, settings
from tests.test_batch_43a_config import _valid_prod_kwargs

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_trusted_proxy_cidrs_validation():
    # Rejects 0.0.0.0/0 and ::/0 and invalid CIDRs
    for bad in (["0.0.0.0/0"], ["::/0"], ["not-a-cidr"], []):
        with pytest.raises(ValidationError):
            Settings(**_valid_prod_kwargs(TRUSTED_PROXY_CIDRS=bad))

    # Valid CIDR succeeds
    s = Settings(**_valid_prod_kwargs(TRUSTED_PROXY_CIDRS=["172.16.0.0/12", "10.0.0.1/32"]))
    assert s.TRUSTED_PROXY_CIDRS == ["172.16.0.0/12", "10.0.0.1/32"]


def test_extract_client_ip_untrusted_vs_trusted_proxy(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", ["172.16.0.0/12"])

    # 1. Untrusted direct client cannot spoof X-Forwarded-For or X-Real-IP
    untrusted_req = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.10"),
        headers={
            "x-forwarded-for": "198.51.100.99",
            "x-real-ip": "198.51.100.88",
        },
    )
    assert rate_limit.extract_client_ip(untrusted_req) == "203.0.113.10"

    # 2. Trusted proxy uses rightmost untrusted IP in X-Forwarded-For
    trusted_multi_req = SimpleNamespace(
        client=SimpleNamespace(host="172.18.0.5"),
        headers={"x-forwarded-for": "1.2.3.4, 198.51.100.25, 172.18.0.6"},
    )
    assert rate_limit.extract_client_ip(trusted_multi_req) == "198.51.100.25"

    # 3. Trusted proxy falls back to X-Real-IP when X-Forwarded-For is absent
    trusted_realip_req = SimpleNamespace(
        client=SimpleNamespace(host="172.18.0.5"),
        headers={"x-real-ip": "198.51.100.77"},
    )
    assert rate_limit.extract_client_ip(trusted_realip_req) == "198.51.100.77"


def test_rate_limiting_isolates_clients_behind_trusted_proxy_and_blocks_spoofing(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_CIDRS", ["172.16.0.0/12"])
    monkeypatch.setattr(settings, "AUTH_LOGIN_IP_MAX_ATTEMPTS", 2)
    monkeypatch.setattr(settings, "AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS", 100)

    # Two distinct clients behind the same Nginx proxy (172.18.0.5)
    client_a_req = SimpleNamespace(
        client=SimpleNamespace(host="172.18.0.5"),
        headers={"x-forwarded-for": "198.51.100.11"},
    )
    client_b_req = SimpleNamespace(
        client=SimpleNamespace(host="172.18.0.5"),
        headers={"x-forwarded-for": "198.51.100.12"},
    )

    rate_limit.enforce_login_rate_limit(client_a_req, "a1@example.com")
    rate_limit.enforce_login_rate_limit(client_a_req, "a2@example.com")
    with pytest.raises(HTTPException) as exc_a:
        rate_limit.enforce_login_rate_limit(client_a_req, "a3@example.com")
    assert exc_a.value.status_code == 429

    # Client B is not blocked by Client A's limit
    rate_limit.enforce_login_rate_limit(client_b_req, "b1@example.com")

    # Untrusted client trying to spoof XFF cannot bypass its own IP bucket
    spoof_1 = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.50"),
        headers={"x-forwarded-for": "10.1.1.1"},
    )
    spoof_2 = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.50"),
        headers={"x-forwarded-for": "10.2.2.2"},
    )
    spoof_3 = SimpleNamespace(
        client=SimpleNamespace(host="203.0.113.50"),
        headers={"x-forwarded-for": "10.3.3.3"},
    )
    rate_limit.enforce_login_rate_limit(spoof_1, "s1@example.com")
    rate_limit.enforce_login_rate_limit(spoof_2, "s2@example.com")
    with pytest.raises(HTTPException) as exc_spoof:
        rate_limit.enforce_login_rate_limit(spoof_3, "s3@example.com")
    assert exc_spoof.value.status_code == 429


def test_nginx_config_syntax_valid_in_container(tmp_path):
    certs_dir = tmp_path / "certs"
    certs_dir.mkdir(parents=True, exist_ok=True)
    # Generate ephemeral self-signed test cert via python/openssl inside alpine or openssl if available
    gen = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "-v",
            f"{certs_dir}:/certs",
            "alpine/openssl",
            "req",
            "-x509",
            "-nodes",
            "-newkey",
            "rsa:2048",
            "-keyout",
            "/certs/tls.key",
            "-out",
            "/certs/tls.crt",
            "-days",
            "1",
            "-subj",
            "/CN=localhost",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if gen.returncode != 0:
        pytest.fail(f"Failed to generate ephemeral test cert: {gen.stderr}")

    nginx_conf = REPO_ROOT / "infra" / "nginx" / "nginx.conf"
    val = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--add-host",
            "api:127.0.0.1",
            "--add-host",
            "frontend:127.0.0.1",
            "-v",
            f"{nginx_conf}:/etc/nginx/nginx.conf:ro",
            "-v",
            f"{certs_dir}:/etc/nginx/certs:ro",
            "nginx:1.27-alpine",
            "nginx",
            "-t",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert val.returncode == 0, f"nginx -t failed:\n{val.stdout}\n{val.stderr}"
