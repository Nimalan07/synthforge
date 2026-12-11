from __future__ import annotations

import base64
import os
import secrets
import socket
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from pydantic import ValidationError
import pytest

from app.core.config import Settings, settings
from app.services.mlflow_tracking.client import configure_mlflow, get_mlflow_client
from tests.test_batch_43a_config import _valid_prod_kwargs

REPO_ROOT = Path(__file__).resolve().parents[2]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def test_prod_rejects_sqlite_localhost_and_missing_mlflow_credentials():
    # Reject SQLite fallback in production
    with pytest.raises(ValidationError) as exc_sqlite:
        Settings(**_valid_prod_kwargs(MLFLOW_BACKEND_STORE_URI="sqlite:////mlflow/mlflow.db"))
    assert "PostgreSQL" in exc_sqlite.value.errors()[0]["msg"]

    # Reject localhost tracking URI in production
    with pytest.raises(ValidationError) as exc_local:
        Settings(**_valid_prod_kwargs(MLFLOW_TRACKING_URI="http://localhost:5000"))
    assert "localhost" in exc_local.value.errors()[0]["msg"]

    # Reject missing or placeholder MLflow credentials without secret leaks
    for field, bad_val in (
        ("MLFLOW_TRACKING_USERNAME", ""),
        ("MLFLOW_TRACKING_PASSWORD", ""),
        ("MLFLOW_TRACKING_PASSWORD", "CHANGE_ME_STRONG_MLFLOW_PASSWORD"),
        ("MLFLOW_TRACKING_PASSWORD", "synthforge_dev_only"),
    ):
        with pytest.raises(ValidationError) as exc_cred:
            Settings(**_valid_prod_kwargs(**{field: bad_val}))
        msg = exc_cred.value.errors()[0]["msg"]
        assert "MLFLOW_TRACKING_" in msg
        if bad_val:
            assert bad_val not in msg


def test_frontend_contains_no_direct_localhost_mlflow_urls():
    experiments_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "experiments" / "page.tsx").read_text(encoding="utf-8")
    monitoring_tsx = (REPO_ROOT / "frontend" / "src" / "app" / "monitoring" / "page.tsx").read_text(encoding="utf-8")
    assert "http://localhost:5000" not in experiments_tsx
    assert "http://localhost:5000" not in monitoring_tsx


@pytest.fixture(scope="module")
def auth_mlflow_stack():
    build = subprocess.run(
        [
            "docker",
            "build",
            "-t",
            "synthforge-mlflow:prod-test",
            "-f",
            str(REPO_ROOT / "infra" / "mlflow" / "Dockerfile"),
            str(REPO_ROOT),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if build.returncode != 0:
        pytest.fail(f"Failed to build MLflow image: {build.stderr}")

    suffix = secrets.token_hex(4)
    net_name = f"synthforge-mlflow-net-{suffix}"
    pg_name = f"synthforge-mlflow-pg-{suffix}"
    mlflow_name = f"synthforge-mlflow-srv-{suffix}"
    port = _free_port()

    pg_pw = f"pg_{secrets.token_hex(8)}"
    mlflow_user = f"mlflow_svc_{suffix}"
    mlflow_pw = f"mlf_{secrets.token_hex(10)}"

    subprocess.run(["docker", "network", "create", net_name], check=True, capture_output=True)
    try:
        pg_run = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                pg_name,
                "--network",
                net_name,
                "-e",
                "POSTGRES_DB=mlflow_db",
                "-e",
                "POSTGRES_USER=mlflow",
                "-e",
                f"POSTGRES_PASSWORD={pg_pw}",
                "postgres:17-alpine",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if pg_run.returncode != 0:
            pytest.fail(f"Failed to start postgres:17-alpine: {pg_run.stderr}")

        # Wait for postgres ready
        deadline = time.monotonic() + 25.0
        while time.monotonic() < deadline:
            chk = subprocess.run(
                ["docker", "exec", pg_name, "pg_isready", "-U", "mlflow", "-d", "mlflow_db"],
                capture_output=True,
                text=True,
                check=False,
            )
            if chk.returncode == 0:
                break
            time.sleep(0.5)
        else:
            pytest.fail("Postgres container did not become ready for MLflow test")

        backend_store_uri = f"postgresql+psycopg2://mlflow:{pg_pw}@{pg_name}:5432/mlflow_db"
        mlflow_run = subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                mlflow_name,
                "--network",
                net_name,
                "-p",
                f"127.0.0.1:{port}:5000",
                "-e",
                f"MLFLOW_BACKEND_STORE_URI={backend_store_uri}",
                "-e",
                f"MLFLOW_AUTH_ADMIN_USERNAME={mlflow_user}",
                "-e",
                f"MLFLOW_AUTH_ADMIN_PASSWORD={mlflow_pw}",
                "-e",
                f"MLFLOW_FLASK_SERVER_SECRET_KEY=mlf_flask_{secrets.token_hex(16)}",
                "-e",
                f"MLFLOW_ALLOWED_HOSTS=127.0.0.1,127.0.0.1:{port},localhost",
                "synthforge-mlflow:prod-test",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if mlflow_run.returncode != 0:
            pytest.fail(f"Failed to start MLflow container: {mlflow_run.stderr}")

        base_url = f"http://127.0.0.1:{port}"
        valid_tok = base64.b64encode(f"{mlflow_user}:{mlflow_pw}".encode("utf-8")).decode("ascii")

        deadline = time.monotonic() + 90.0
        last_err: Exception | None = None
        while time.monotonic() < deadline:
            try:
                req = Request(
                    f"{base_url}/health",
                    headers={"Authorization": f"Basic {valid_tok}"},
                )
                with urlopen(req, timeout=2.0) as resp:
                    if resp.status == 200:
                        break
            except Exception as exc:  # pragma: no cover - startup polling
                last_err = exc
                time.sleep(0.5)
        else:
            logs = subprocess.run(["docker", "logs", mlflow_name], capture_output=True, text=True, check=False)
            pytest.fail(f"MLflow container did not become ready ({last_err}): {logs.stdout}\n{logs.stderr}")

        yield {
            "base_url": base_url,
            "username": mlflow_user,
            "password": mlflow_pw,
            "valid_tok": valid_tok,
        }
    finally:
        subprocess.run(["docker", "rm", "-f", mlflow_name], capture_output=True, check=False)
        subprocess.run(["docker", "rm", "-f", pg_name], capture_output=True, check=False)
        subprocess.run(["docker", "network", "rm", net_name], capture_output=True, check=False)


def test_real_postgres_authenticated_mlflow_rejects_unauth_and_tracks_runs(auth_mlflow_stack, tmp_path, monkeypatch):
    base_url = auth_mlflow_stack["base_url"]

    # 1. Unauthenticated request rejected (401)
    with pytest.raises(HTTPError) as unauth_exc:
        urlopen(f"{base_url}/api/2.0/mlflow/experiments/search?max_results=5", timeout=5.0)
    assert unauth_exc.value.code == 401

    # 2. Invalid credentials rejected (401)
    bad_tok = base64.b64encode(b"wrong_user:wrong_pass").decode("ascii")
    bad_req = Request(
        f"{base_url}/api/2.0/mlflow/experiments/search?max_results=5",
        headers={"Authorization": f"Basic {bad_tok}"},
    )
    with pytest.raises(HTTPError) as bad_exc:
        urlopen(bad_req, timeout=5.0)
    assert bad_exc.value.code == 401

    # 3. Valid backend credentials work via configure_mlflow() and get_mlflow_client()
    monkeypatch.setattr(settings, "MLFLOW_TRACKING_URI", base_url)
    monkeypatch.setattr(settings, "MLFLOW_EXPERIMENT_NAME", "batch43c_pg_auth_exp")
    monkeypatch.setattr(settings, "MLFLOW_TRACKING_USERNAME", auth_mlflow_stack["username"])
    monkeypatch.setattr(settings, "MLFLOW_TRACKING_PASSWORD", auth_mlflow_stack["password"])

    try:
        mlf = configure_mlflow()
        client = get_mlflow_client()
        exp = client.get_experiment_by_name("batch43c_pg_auth_exp")
        assert exp is not None

        artifact_file = tmp_path / "sample_metric.txt"
        artifact_file.write_text("ok", encoding="utf-8")

        with mlf.start_run(run_name="batch43c-run") as run:
            mlf.log_param("algorithm", "gaussian_copula")
            mlf.log_metric("fidelity", 0.92)
            mlf.log_artifact(str(artifact_file))
            run_id = run.info.run_id

        fetched = client.get_run(run_id)
        assert fetched.data.params["algorithm"] == "gaussian_copula"
        assert fetched.data.metrics["fidelity"] == pytest.approx(0.92)
    finally:
        os.environ.pop("MLFLOW_TRACKING_USERNAME", None)
        os.environ.pop("MLFLOW_TRACKING_PASSWORD", None)
