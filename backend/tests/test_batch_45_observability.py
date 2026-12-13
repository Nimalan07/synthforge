from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

from fastapi.testclient import TestClient
from pydantic import ValidationError
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import TimeoutError as SATimeoutError
from sqlalchemy.pool import QueuePool

from app.api.v1 import health as health_api
from app.core import metrics
from app.core.config import Settings, settings
from app.core.database import get_db
from app.main import app
from app.workers import celery_app as celery_mod
from app.workers.tasks import maintenance_tasks
from tests.test_batch_43a_config import _valid_prod_kwargs

REPO_ROOT = Path(__file__).resolve().parents[2]


def test_liveness_independent_of_dependencies_and_readiness_reflects_db_redis(monkeypatch):
    with TestClient(app) as client:
        # 1. Liveness stays 200 even when DB & Redis fail
        def _broken_db():
            class _BrokenSession:
                def execute(self, *_a, **_kw):
                    raise RuntimeError("db down")
            yield _BrokenSession()

        app.dependency_overrides[get_db] = _broken_db
        monkeypatch.setattr(health_api, "_check_redis_ping", lambda timeout=0.8: False)
        monkeypatch.setattr(health_api, "_check_mlflow_status", lambda timeout=0.8: "unreachable")
        try:
            r_live = client.get("/api/v1/health/live")
            assert r_live.status_code == 200
            assert r_live.json()["status"] == "alive"

            r_unready = client.get("/api/v1/health/ready")
            assert r_unready.status_code == 503
            body = r_unready.json()
            assert body["status"] == "unready"
            assert body["components"]["database"] == "unhealthy"
            assert body["components"]["redis"] == "unhealthy"
        finally:
            app.dependency_overrides.pop(get_db, None)

        # 2. Readiness recovers when DB & Redis are healthy (even if MLflow is unreachable)
        monkeypatch.setattr(health_api, "_check_redis_ping", lambda timeout=0.8: True)
        monkeypatch.setattr(health_api, "_check_mlflow_status", lambda timeout=0.8: "unreachable")
        r_ready = client.get("/api/v1/health/ready")
        assert r_ready.status_code == 200
        ready_body = r_ready.json()
        assert ready_body["status"] == "ready"
        assert ready_body["components"]["database"] == "healthy"
        assert ready_body["components"]["redis"] == "healthy"
        assert ready_body["components"]["mlflow"] == "unreachable"

        # 3. /health/workers requires auth
        assert client.get("/api/v1/health/workers").status_code == 401


def test_db_pool_settings_validation_and_exhaustion_recovery(tmp_path):
    for bad_kw in (
        {"DB_POOL_SIZE": 0},
        {"DB_MAX_OVERFLOW": -1},
        {"DB_POOL_TIMEOUT": 0},
        {"DB_POOL_RECYCLE": -1},
    ):
        with pytest.raises(ValidationError):
            Settings(**_valid_prod_kwargs(**bad_kw))

    # Test QueuePool exhaustion & recovery with a 1-connection pool
    db_path = tmp_path / "pool_test.db"
    pool_engine = create_engine(
        f"sqlite:///{db_path.as_posix()}",
        poolclass=QueuePool,
        pool_size=1,
        max_overflow=0,
        pool_timeout=0.3,
    )
    try:
        conn1 = pool_engine.connect()
        conn1.execute(text("SELECT 1"))
        with pytest.raises(SATimeoutError):
            pool_engine.connect()
        conn1.close()

        # Recovers cleanly once connection is returned
        with pool_engine.connect() as conn2:
            assert conn2.execute(text("SELECT 1")).scalar() == 1
    finally:
        pool_engine.dispose()


def test_graceful_shutdown_hooks_dispose_engine_and_preserve_dp_state(monkeypatch):
    disposed = {"api": 0, "worker": 0}
    monkeypatch.setattr("app.main.engine.dispose", lambda: disposed.__setitem__("api", disposed["api"] + 1))
    with TestClient(app) as client:
        assert client.get("/api/v1/health/live").status_code == 200
    assert disposed["api"] >= 1

    monkeypatch.setattr(celery_mod.engine, "dispose", lambda: disposed.__setitem__("worker", disposed["worker"] + 1))
    celery_mod._on_worker_shutting_down(sig="SIGTERM", how="warm")
    assert celery_mod._WORKER_SHUTTING_DOWN is True
    celery_mod._on_worker_shutdown()
    assert disposed["worker"] >= 1
    celery_mod._WORKER_SHUTTING_DOWN = False

    # Beat heartbeat helper handles Redis outage gracefully
    monkeypatch.setattr(
        maintenance_tasks,
        "get_redis_client",
        lambda **_kw: (_ for _ in ()).throw(ConnectionError("redis down")),
    )
    maintenance_tasks._record_beat_heartbeat()


def test_metrics_cardinality_and_backup_storage_observability(tmp_path, monkeypatch):
    backup_root = tmp_path / "backups"
    backup_root.mkdir()
    monkeypatch.setattr(settings, "BACKUP_ROOT", str(backup_root))

    # Successful backup status reflected in metrics
    (backup_root / ".status.json").write_text(
        json.dumps(
            {
                "last_backup_id": "20261211T120000Z-abcd1234",
                "last_status": "completed",
                "last_completed_at": datetime.now(timezone.utc).isoformat(),
                "duration_seconds": 12.5,
                "encrypted": True,
            }
        ),
        encoding="utf-8",
    )
    metrics.refresh_platform_gauges()
    assert metrics.BACKUP_LAST_STATUS._value.get() == 1.0
    assert metrics.BACKUP_DURATION_SECONDS._value.get() == pytest.approx(12.5)

    # Failed backup status updates gauge to 0.0
    (backup_root / ".status.json").write_text(
        json.dumps({"last_backup_id": "20261211T130000Z-deadbeef", "last_status": "failed"}),
        encoding="utf-8",
    )
    metrics.refresh_platform_gauges()
    assert metrics.BACKUP_LAST_STATUS._value.get() == 0.0

    # Low-disk warning triggers when threshold exceeds free bytes
    monkeypatch.setattr(settings, "STORAGE_LOW_DISK_THRESHOLD_BYTES", 10**18)
    metrics.refresh_platform_gauges()
    assert metrics.STORAGE_LOW_DISK_WARNING.labels(volume="backup_storage")._value.get() == 1.0

    # Verify /metrics output contains no forbidden high-cardinality labels
    with TestClient(app) as client:
        monkeypatch.setattr(settings, "METRICS_AUTH_TOKEN", "metrics_test_tok_123")
        r = client.get("/metrics", headers={"Authorization": "Bearer metrics_test_tok_123"})
        assert r.status_code == 200
        body = r.text
        for forbidden in ("user_id=", "organization_id=", "dataset_id=", "project_id=", "job_id=", "request_id="):
            assert forbidden not in body
        for expected_metric in (
            "synthforge_api_ready",
            "synthforge_db_up",
            "synthforge_redis_up",
            "synthforge_celery_queue_depth",
            "synthforge_backup_last_status",
            "synthforge_storage_free_bytes",
        ):
            assert expected_metric in body


def test_prometheus_config_alerts_and_grafana_dashboards_valid():
    prom_dir = REPO_ROOT / "infra" / "prometheus"
    val_cfg = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "promtool",
            "-v",
            f"{prom_dir / 'prometheus.prod.yml'}:/etc/prometheus/prometheus.yml:ro",
            "-v",
            f"{prom_dir / 'alerts.yml'}:/etc/prometheus/alerts.yml:ro",
            "-v",
            f"{prom_dir / 'metrics_token.example'}:/etc/prometheus/metrics_token:ro",
            "prom/prometheus:v3.2.1",
            "check",
            "config",
            "/etc/prometheus/prometheus.yml",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert val_cfg.returncode == 0, f"promtool check config failed:\n{val_cfg.stdout}\n{val_cfg.stderr}"

    val_rules = subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--entrypoint",
            "promtool",
            "-v",
            f"{prom_dir / 'alerts.yml'}:/etc/prometheus/alerts.yml:ro",
            "prom/prometheus:v3.2.1",
            "check",
            "rules",
            "/etc/prometheus/alerts.yml",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert val_rules.returncode == 0, f"promtool check rules failed:\n{val_rules.stdout}\n{val_rules.stderr}"

    dash_dir = REPO_ROOT / "infra" / "grafana" / "dashboards"
    for fname in (
        "01-application-overview.json",
        "02-celery-background-jobs.json",
        "03-database-infrastructure.json",
        "04-backup-recovery.json",
    ):
        fpath = dash_dir / fname
        assert fpath.exists(), f"Missing dashboard {fname}"
        data = json.loads(fpath.read_text(encoding="utf-8"))
        assert len(data["panels"]) >= 4
        for panel in data["panels"]:
            for target in panel["targets"]:
                assert "synthforge_" in target["expr"]
