from __future__ import annotations

import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, OpenerDirector, Request, build_opener, urlopen

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
FRONTEND_DIR = REPO_ROOT / "frontend"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class _NoRedirectHandler(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def test_production_compose_network_and_port_isolation():
    env = os.environ.copy()
    env.update(
        {
            "POSTGRES_PASSWORD": "placeholder_pg_pass",
            "REDIS_PASSWORD": "placeholder_redis_pass",
            "REDIS_URL": "redis://:placeholder_redis_pass@redis:6379/0",
            "CELERY_BROKER_URL": "redis://:placeholder_redis_pass@redis:6379/0",
            "CELERY_RESULT_BACKEND": "redis://:placeholder_redis_pass@redis:6379/1",
            "MLFLOW_BACKEND_STORE_URI": "postgresql+psycopg2://mlflow:placeholder_mlf_pg@postgres:5432/mlflow_db",
            "MLFLOW_TRACKING_USERNAME": "mlflow_svc",
            "MLFLOW_TRACKING_PASSWORD": "placeholder_mlf_pass",
            "MLFLOW_FLASK_SERVER_SECRET_KEY": "placeholder_mlf_flask_secret_key",
            "JWT_SECRET_KEY": "placeholder_prod_secret_key_at_least_32_chars_long",
            "METRICS_AUTH_TOKEN": "placeholder_metrics_token_value",
            "GRAFANA_ADMIN_PASSWORD": "placeholder_grafana_pass",
            "ALLOWED_HOSTS": '["api.synthforge.example"]',
            "ALLOWED_ORIGINS": '["https://app.synthforge.example"]',
            "TRUSTED_PROXY_CIDRS": '["172.16.0.0/12"]',
            "BACKUP_ENCRYPTION_KEY": "placeholder_backup_encryption_key_32chars",
        }
    )
    res = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "docker-compose.yml",
            "-f",
            "docker-compose.prod.yml",
            "config",
            "--format",
            "json",
        ],
        cwd=str(REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    cfg = json.loads(res.stdout)

    # Internal network must be marked internal: true
    assert cfg["networks"]["synthforge_internal"]["internal"] is True

    services = cfg["services"]
    # Only nginx publishes host ports
    for svc_name, svc in services.items():
        if svc_name == "nginx":
            published = {int(p["published"]) for p in svc.get("ports", [])}
            assert published == {80, 443}
        else:
            assert not svc.get("ports"), f"Internal/app service {svc_name} must not publish host ports"

    # Sensitive internal services must only belong to synthforge_internal
    for internal_only in (
        "postgres",
        "redis",
        "mlflow",
        "prometheus",
        "grafana",
        "worker-cpu",
        "worker-isolated",
        "worker-eval",
        "worker-maintenance",
        "celery-beat",
        "migrate",
        "backup",
    ):
        assert list(services[internal_only]["networks"].keys()) == ["synthforge_internal"]


def test_live_nginx_https_e2e_auth_cookies_csrf_and_csp(tmp_path):
    certs_dir = tmp_path / "certs"
    certs_dir.mkdir(parents=True, exist_ok=True)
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
        pytest.fail(f"Failed to create self-signed cert: {gen.stderr}")

    api_port = _free_port()
    fe_port = _free_port()
    http_port = _free_port()
    https_port = _free_port()

    nginx_conf_path = tmp_path / "nginx.e2e.conf"
    nginx_conf_text = (REPO_ROOT / "infra" / "nginx" / "nginx.conf").read_text(encoding="utf-8")
    nginx_conf_text = nginx_conf_text.replace("server api:8000;", f"server host.docker.internal:{api_port};")
    nginx_conf_text = nginx_conf_text.replace("server frontend:3000;", f"server host.docker.internal:{fe_port};")
    nginx_conf_path.write_text(nginx_conf_text, encoding="utf-8")

    # Start ephemeral authenticated Redis for API rate-limit & JWT revocation
    redis_port = _free_port()
    redis_pw = f"e2e_red_{secrets.token_hex(8)}"
    redis_name = f"synthforge-e2e-redis-{secrets.token_hex(4)}"
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            redis_name,
            "-p",
            f"127.0.0.1:{redis_port}:6379",
            "redis:7-alpine",
            "redis-server",
            "--requirepass",
            redis_pw,
        ],
        check=True,
        capture_output=True,
    )

    api_env = os.environ.copy()
    api_env.update(
        {
            "APP_ENV": "production",
            "JWT_SECRET_KEY": f"E2E_Prod_JWT_Secret_Key_{secrets.token_hex(16)}",
            "DATABASE_URL": f"sqlite:///{(tmp_path / 'e2e.db').as_posix()}",
            # Use valid postgresql string? Settings validates DATABASE_URL in production,
            # so point at the running local postgres or keep test focused via monkeypatched app?
        }
    )

    # Note: Settings() enforces PostgreSQL in APP_ENV=production. Use a dedicated temp sqlite?
    # Instead, spin an ephemeral postgres:17-alpine container so Settings(APP_ENV=production) runs unmodified!
    pg_port = _free_port()
    pg_pw = f"e2e_pg_{secrets.token_hex(8)}"
    pg_name = f"synthforge-e2e-pg-{secrets.token_hex(4)}"
    subprocess.run(
        [
            "docker",
            "run",
            "-d",
            "--rm",
            "--name",
            pg_name,
            "-p",
            f"127.0.0.1:{pg_port}:5432",
            "-e",
            "POSTGRES_DB=synthforge_e2e",
            "-e",
            "POSTGRES_USER=synthforge_e2e",
            "-e",
            f"POSTGRES_PASSWORD={pg_pw}",
            "postgres:17-alpine",
        ],
        check=True,
        capture_output=True,
    )

    nginx_name = f"synthforge-e2e-nginx-{secrets.token_hex(4)}"
    api_proc = None
    fe_proc = None
    try:
        # Wait for postgres ready
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            chk = subprocess.run(
                ["docker", "exec", pg_name, "pg_isready", "-U", "synthforge_e2e", "-d", "synthforge_e2e"],
                capture_output=True,
                check=False,
            )
            if chk.returncode == 0:
                break
            time.sleep(0.5)
        else:
            pytest.fail("E2E Postgres did not become ready")

        db_url = f"postgresql+psycopg://synthforge_e2e:{pg_pw}@127.0.0.1:{pg_port}/synthforge_e2e"
        redis_url_0 = f"redis://:{redis_pw}@127.0.0.1:{redis_port}/0"
        redis_url_1 = f"redis://:{redis_pw}@127.0.0.1:{redis_port}/1"

        api_env.update(
            {
                "APP_ENV": "production",
                "DATABASE_URL": db_url,
                "REDIS_PASSWORD": redis_pw,
                "REDIS_URL": redis_url_0,
                "CELERY_BROKER_URL": redis_url_0,
                "CELERY_RESULT_BACKEND": redis_url_1,
                "MLFLOW_TRACKING_URI": "http://mlflow:5000",
                "MLFLOW_BACKEND_STORE_URI": db_url,
                "MLFLOW_TRACKING_USERNAME": "mlflow_e2e",
                "MLFLOW_TRACKING_PASSWORD": f"mlf_{secrets.token_hex(8)}",
                "ALLOWED_HOSTS": f'["e2e.synthforge.test","127.0.0.1:{https_port}","127.0.0.1"]',
                "ALLOWED_ORIGINS": f'["https://e2e.synthforge.test","https://127.0.0.1:{https_port}"]',
                "TRUSTED_PROXY_CIDRS": '["172.16.0.0/12","127.0.0.1/32"]',
                "METRICS_AUTH_TOKEN": f"metrics_{secrets.token_hex(12)}",
            }
        )

        # Run Alembic migrations against the ephemeral E2E Postgres DB
        mig = subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            cwd=str(BACKEND_DIR),
            env=api_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert mig.returncode == 0, f"Alembic migration failed: {mig.stderr}"

        # Start FastAPI
        api_proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "0.0.0.0",
                "--port",
                str(api_port),
            ],
            cwd=str(BACKEND_DIR),
            env=api_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Start Next.js production standalone server
        standalone_server = FRONTEND_DIR / ".next" / "standalone" / "server.js"
        if not standalone_server.exists():
            pytest.fail("Next.js standalone server not found; run npm run build in frontend first")
        node_bin = shutil.which("node") or shutil.which("node.exe")
        if not node_bin:
            pytest.fail("Node.js runtime not found in PATH")
        static_src = FRONTEND_DIR / ".next" / "static"
        static_dst = standalone_server.parent / ".next" / "static"
        if static_src.exists() and not static_dst.exists():
            shutil.copytree(static_src, static_dst, dirs_exist_ok=True)
        fe_env = os.environ.copy()
        fe_env.update({"PORT": str(fe_port), "HOSTNAME": "0.0.0.0", "NODE_ENV": "production"})
        fe_proc = subprocess.Popen(
            [node_bin, str(standalone_server)],
            cwd=str(standalone_server.parent),
            env=fe_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Start Nginx HTTPS proxy
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                nginx_name,
                "--add-host",
                "host.docker.internal:host-gateway",
                "-p",
                f"127.0.0.1:{http_port}:80",
                "-p",
                f"127.0.0.1:{https_port}:443",
                "-v",
                f"{nginx_conf_path}:/etc/nginx/nginx.conf:ro",
                "-v",
                f"{certs_dir}:/etc/nginx/certs:ro",
                "nginx:1.27-alpine",
            ],
            check=True,
            capture_output=True,
        )

        ssl_ctx = ssl._create_unverified_context()
        https_opener = build_opener(
            _NoRedirectHandler(),
            # Pass unverified SSL context for ephemeral self-signed test cert only
            __import__("urllib.request").request.HTTPSHandler(context=ssl_ctx),
        )

        # Wait for HTTPS /api/v1/health through Nginx
        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            try:
                with https_opener.open(f"https://127.0.0.1:{https_port}/api/v1/health", timeout=2.0) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.4)
        else:
            pytest.fail("Nginx -> FastAPI HTTPS health endpoint did not become ready")

        # 1. HTTP redirects to HTTPS (301)
        http_opener = build_opener(_NoRedirectHandler())
        with pytest.raises(HTTPError) as redir_exc:
            http_opener.open(f"http://127.0.0.1:{http_port}/login", timeout=5.0)
        assert redir_exc.value.code == 301
        assert redir_exc.value.headers["Location"].startswith("https://")

        # 2. HTTPS frontend /login serves CSP + HSTS + matching script nonces
        with https_opener.open(f"https://127.0.0.1:{https_port}/login", timeout=5.0) as fe_resp:
            assert fe_resp.status == 200
            csp = fe_resp.headers.get("Content-Security-Policy", "")
            hsts = fe_resp.headers.get("Strict-Transport-Security", "")
            assert "default-src 'self'" in csp
            assert "max-age=31536000" in hsts
            html = fe_resp.read().decode("utf-8")
            nonce_m = re.search(r"'nonce-([^']+)'", csp)
            assert nonce_m
            assert f'nonce="{nonce_m.group(1)}"' in html

        # 3. Register + Login through Nginx -> Secure + HttpOnly + SameSite=Lax cookie
        email = f"e2e_{secrets.token_hex(4)}@example.com"
        password = "E2E_StrongPassword123!"
        reg_req = Request(
            f"https://127.0.0.1:{https_port}/api/v1/auth/register",
            data=json.dumps({"email": email, "password": password, "display_name": "E2E User"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with https_opener.open(reg_req, timeout=5.0) as reg_resp:
            assert reg_resp.status == 201

        login_req = Request(
            f"https://127.0.0.1:{https_port}/api/v1/auth/login",
            data=json.dumps({"email": email, "password": password}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with https_opener.open(login_req, timeout=5.0) as login_resp:
            assert login_resp.status == 200
            set_cookie = login_resp.headers.get("Set-Cookie", "")
            assert "HttpOnly" in set_cookie
            assert "Secure" in set_cookie
            assert "SameSite=lax" in set_cookie or "SameSite=Lax" in set_cookie
            cookie_pair = set_cookie.split(";", 1)[0]

        # 4. Cookie-authenticated GET /api/v1/auth/me succeeds
        me_req = Request(
            f"https://127.0.0.1:{https_port}/api/v1/auth/me",
            headers={"Cookie": cookie_pair},
        )
        with https_opener.open(me_req, timeout=5.0) as me_resp:
            assert me_resp.status == 200

        # 5. Cookie-authenticated unsafe POST without Origin/CSRF rejected (403)
        csrf_fail_req = Request(
            f"https://127.0.0.1:{https_port}/api/v1/organizations/",
            data=json.dumps({"name": "Blocked Org"}).encode("utf-8"),
            headers={"Content-Type": "application/json", "Cookie": cookie_pair},
            method="POST",
        )
        with pytest.raises(HTTPError) as csrf_exc:
            https_opener.open(csrf_fail_req, timeout=5.0)
        assert csrf_exc.value.code == 403

        # 6. Cookie-authenticated unsafe POST WITH valid Origin & X-Requested-With succeeds
        csrf_ok_req = Request(
            f"https://127.0.0.1:{https_port}/api/v1/organizations/",
            data=json.dumps({"name": "Allowed Org"}).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Cookie": cookie_pair,
                "Origin": f"https://127.0.0.1:{https_port}",
                "X-Requested-With": "XMLHttpRequest",
            },
            method="POST",
        )
        with https_opener.open(csrf_ok_req, timeout=5.0) as csrf_ok_resp:
            assert csrf_ok_resp.status in (200, 201)

        # 7. Logout revokes JWT in Redis; subsequent request returns 401
        logout_req = Request(
            f"https://127.0.0.1:{https_port}/api/v1/auth/logout",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Cookie": cookie_pair,
                "Origin": f"https://127.0.0.1:{https_port}",
                "X-Requested-With": "XMLHttpRequest",
            },
            method="POST",
        )
        with https_opener.open(logout_req, timeout=5.0) as logout_resp:
            assert logout_resp.status == 200

        with pytest.raises(HTTPError) as revoked_exc:
            https_opener.open(me_req, timeout=5.0)
        assert revoked_exc.value.code == 401
    finally:
        subprocess.run(["docker", "rm", "-f", nginx_name], capture_output=True, check=False)
        if api_proc is not None:
            api_proc.terminate()
            try:
                api_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                api_proc.kill()
        if fe_proc is not None:
            fe_proc.terminate()
            try:
                fe_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                fe_proc.kill()
        subprocess.run(["docker", "rm", "-f", pg_name], capture_output=True, check=False)
        subprocess.run(["docker", "rm", "-f", redis_name], capture_output=True, check=False)
