from __future__ import annotations

import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time
import uuid

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import hash_password
from app.main import app
from app.storage.local import LocalStorage
from app.models import (
    BackgroundJob,
    DPSynthesisRun,
    Dataset,
    DatasetVersion,
    EvaluationRun,
    Organization,
    OrganizationMember,
    PreprocessingRun,
    Project,
    SynthesisRun,
    User,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
BACKUP_SCRIPT_DIR = REPO_ROOT / "infra" / "backup"

if str(BACKUP_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(BACKUP_SCRIPT_DIR))

import backup_manager  # noqa: E402
import migrate as migrate_runner  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="module")
def backup_pg_stack(tmp_path_factory):
    build = subprocess.run(
        [
            "docker",
            "build",
            "-t",
            "synthforge-backup:prod-test",
            "-f",
            str(REPO_ROOT / "infra" / "backup" / "Dockerfile"),
            str(REPO_ROOT),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if build.returncode != 0:
        pytest.fail(f"Failed to build backup image: {build.stderr}")

    suffix = secrets.token_hex(4)
    net_name = f"synthforge-bk-net-{suffix}"
    pg_name = f"synthforge-bk-pg-{suffix}"
    pg_port = _free_port()
    pg_pw = f"bkpg_{secrets.token_hex(8)}"

    subprocess.run(["docker", "network", "create", net_name], check=True, capture_output=True)
    try:
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--rm",
                "--name",
                pg_name,
                "--network",
                net_name,
                "-p",
                f"127.0.0.1:{pg_port}:5432",
                "-e",
                "POSTGRES_DB=synthforge_db",
                "-e",
                "POSTGRES_USER=synthforge",
                "-e",
                f"POSTGRES_PASSWORD={pg_pw}",
                "postgres:17-alpine",
            ],
            check=True,
            capture_output=True,
        )

        deadline = time.monotonic() + 30.0
        while time.monotonic() < deadline:
            chk = subprocess.run(
                ["docker", "exec", pg_name, "psql", "-U", "synthforge", "-d", "synthforge_db", "-c", "SELECT 1"],
                capture_output=True,
                check=False,
            )
            if chk.returncode == 0:
                break
            time.sleep(0.5)
        else:
            pytest.fail("Postgres container did not become ready for backup tests")

        # Create mlflow_db and isolated staging databases
        for extra_db in ("mlflow_db", "synthforge_staging", "mlflow_staging", "synthforge_mig_test"):
            subprocess.run(
                [
                    "docker",
                    "exec",
                    pg_name,
                    "psql",
                    "-U",
                    "synthforge",
                    "-d",
                    "synthforge_db",
                    "-c",
                    f"CREATE DATABASE {extra_db};",
                ],
                check=True,
                capture_output=True,
            )

        # Migrate synthforge_db to head via Alembic
        app_db_url = f"postgresql+psycopg://synthforge:{pg_pw}@127.0.0.1:{pg_port}/synthforge_db"
        env = os.environ.copy()
        env["DATABASE_URL"] = app_db_url
        mig = subprocess.run(
            [str(BACKEND_DIR / "venv" / "Scripts" / "alembic.exe"), "upgrade", "head"],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert mig.returncode == 0, mig.stderr

        # Seed representative records in synthforge_db & mlflow_db
        tmp_dir = tmp_path_factory.mktemp("bk_data")
        storage_dir = tmp_dir / "storage"
        mlflow_art_dir = tmp_dir / "mlflow_artifacts"
        backup_root = tmp_dir / "backups"
        storage_dir.mkdir(parents=True)
        mlflow_art_dir.mkdir(parents=True)
        backup_root.mkdir(parents=True)

        ds_key = "datasets/org1/sample.csv"
        ver_key = "datasets/org1/sample_v1.csv"
        prep_key = "preprocessing/org1/prep.csv"
        syn_key = "synthesis/org1/syn.csv"
        dp_key = "synthesis/org1/dp.csv"
        eval_key = "evaluations/org1/eval.json"
        (storage_dir / "datasets" / "org1").mkdir(parents=True)
        (storage_dir / "preprocessing" / "org1").mkdir(parents=True)
        (storage_dir / "synthesis" / "org1").mkdir(parents=True)
        (storage_dir / "evaluations" / "org1").mkdir(parents=True)
        (storage_dir / ds_key).write_text("col_a,col_b\n1,2\n", encoding="utf-8")
        (storage_dir / ver_key).write_text("col_a,col_b\n1,2\n", encoding="utf-8")
        (storage_dir / prep_key).write_text("col_a,col_b\n1,2\n", encoding="utf-8")
        (storage_dir / syn_key).write_text("col_a,col_b\n1,3\n", encoding="utf-8")
        (storage_dir / dp_key).write_text("col_a,col_b\n1,4\n", encoding="utf-8")
        (storage_dir / eval_key).write_text('{"overall_score": 0.91}', encoding="utf-8")
        (mlflow_art_dir / "run_1").mkdir(parents=True)
        (mlflow_art_dir / "run_1" / "metric.txt").write_text("fidelity=0.95", encoding="utf-8")

        user_password = "RecoveryTestPassword123!"
        engine = create_engine(app_db_url)
        with Session(engine) as session:
            user = User(
                email="bk@example.com",
                display_name="Backup User",
                password_hash=hash_password(user_password),
                is_active=True,
            )
            session.add(user)
            session.flush()

            org = Organization(name="Backup Org", created_by_user_id=user.id)
            session.add(org)
            session.flush()

            member = OrganizationMember(organization_id=org.id, user_id=user.id, role="owner")
            session.add(member)

            proj = Project(organization_id=org.id, name="Backup Project")
            session.add(proj)
            session.flush()

            ds = Dataset(
                project_id=proj.id,
                name="DS1",
                original_filename="sample.csv",
                storage_key=ds_key,
                file_format="csv",
                file_size_bytes=16,
                row_count=1,
                column_count=2,
            )
            session.add(ds)
            session.flush()

            ver = DatasetVersion(
                dataset_id=ds.id,
                version_number=1,
                original_filename="sample.csv",
                storage_key=ver_key,
                file_format="csv",
                file_size_bytes=16,
                sha256_hash="0" * 64,
                row_count=1,
                column_count=2,
            )
            session.add(ver)
            session.flush()

            prep = PreprocessingRun(
                dataset_version_id=ver.id,
                status="completed",
                config={},
                output_storage_key=prep_key,
            )
            session.add(prep)

            syn = SynthesisRun(
                dataset_version_id=ver.id,
                algorithm="gaussian_copula",
                status="succeeded",
                configuration={},
                requested_rows=1,
                generated_rows=1,
                artifact_key=syn_key,
                artifact_format="csv",
            )
            session.add(syn)
            session.flush()

            ev = EvaluationRun(
                synthesis_run_id=syn.id,
                status="completed",
                overall_score=0.91,
                report_key=eval_key,
            )
            session.add(ev)

            dp = DPSynthesisRun(
                dataset_version_id=ver.id,
                algorithm="dp_vae",
                status="succeeded",
                dp_status="experimental",
                configuration={},
                requested_epsilon=5.0,
                achieved_epsilon=4.99,
                delta=1e-5,
                max_grad_norm=1.0,
                requested_rows=1,
                generated_rows=1,
                artifact_key=dp_key,
            )
            session.add(dp)
            session.flush()

            job = BackgroundJob(
                job_type="dp_synthesis",
                status="completed",
                progress=100,
                organization_id=org.id,
                user_id=user.id,
                project_id=proj.id,
                dataset_id=ds.id,
                dataset_version_id=ver.id,
                dp_synthesis_run_id=dp.id,
                retry_count=0,
            )
            session.add(job)
            session.commit()
            seeded_ids = {
                "email": user.email,
                "password": user_password,
                "dataset_id": str(ds.id),
                "version_id": str(ver.id),
                "prep_id": str(prep.id),
                "syn_id": str(syn.id),
                "dp_id": str(dp.id),
            }
        engine.dispose()

        mlflow_db_url = f"postgresql+psycopg://synthforge:{pg_pw}@127.0.0.1:{pg_port}/mlflow_db"
        ml_engine = create_engine(mlflow_db_url)
        with ml_engine.begin() as conn:
            conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL);"))
            conn.execute(text("INSERT INTO alembic_version (version_num) VALUES ('mlflow_head_1');"))
            conn.execute(text("CREATE TABLE experiments (experiment_id INT PRIMARY KEY, name VARCHAR(256));"))
            conn.execute(text("INSERT INTO experiments (experiment_id, name) VALUES (1, 'synthforge');"))
        ml_engine.dispose()

        yield {
            "net_name": net_name,
            "pg_name": pg_name,
            "pg_port": pg_port,
            "pg_pw": pg_pw,
            "storage_dir": storage_dir,
            "mlflow_art_dir": mlflow_art_dir,
            "backup_root": backup_root,
            "tmp_dir": tmp_dir,
            "ds_key": ds_key,
            "prep_key": prep_key,
            "syn_key": syn_key,
            "dp_key": dp_key,
            "eval_key": eval_key,
            "seeded_ids": seeded_ids,
            "enc_key": f"BackupEncKey_{secrets.token_hex(16)}",
        }
    finally:
        subprocess.run(["docker", "rm", "-f", pg_name], capture_output=True, check=False)
        subprocess.run(["docker", "network", "rm", net_name], capture_output=True, check=False)


def _run_backup_container(stack: dict, sub_args: list[str], extra_env: dict[str, str] | None = None, extra_vols: list[str] | None = None) -> subprocess.CompletedProcess[str]:
    cmd = [
        "docker",
        "run",
        "--rm",
        "--user",
        "0",
        "--network",
        stack["net_name"],
        "--entrypoint",
        "python3",
        "-e",
        "APP_ENV=production",
        "-e",
        f"PGHOST={stack['pg_name']}",
        "-e",
        "PGPORT=5432",
        "-e",
        "PGUSER=synthforge",
        "-e",
        f"POSTGRES_PASSWORD={stack['pg_pw']}",
        "-e",
        f"BACKUP_ENCRYPTION_KEY={stack['enc_key']}",
        "-v",
        f"{stack['backup_root']}:/backups",
        "-v",
        f"{stack['storage_dir']}:/app/storage",
        "-v",
        f"{stack['mlflow_art_dir']}:/mlflow/artifacts",
    ]
    if extra_env:
        for k, v in extra_env.items():
            cmd.extend(["-e", f"{k}={v}"])
    if extra_vols:
        for v in extra_vols:
            cmd.extend(["-v", v])
    cmd.extend(["synthforge-backup:prod-test", "/usr/local/bin/backup_manager.py", *sub_args])
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


def test_encrypted_backup_staging_restore_and_failure_safety(backup_pg_stack, monkeypatch):
    stack = backup_pg_stack

    # 1. Backup creation & encryption verification
    res_bk = _run_backup_container(stack, ["backup"])
    assert res_bk.returncode == 0, f"Backup failed:\n{res_bk.stdout}\n{res_bk.stderr}"

    status_data = json.loads((stack["backup_root"] / ".status.json").read_text(encoding="utf-8"))
    assert status_data["last_status"] == "completed"
    assert status_data["encrypted"] is True
    backup_id = status_data["last_backup_id"]

    manifests = list(stack["backup_root"].glob(f"*/*/*/{backup_id}/manifest.json"))
    assert len(manifests) == 1
    manifest_dir = manifests[0].parent
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["encrypted"] is True
    assert manifest["encryption_algorithm"] == "AES-256-GCM"
    assert manifest["encryption_kdf"].startswith("PBKDF2-HMAC-SHA256")
    assert manifest["encryption_key_version"] == "v1"
    assert manifest["artifacts"]["referenced_db_keys_count"] == 6
    assert manifest["artifacts"]["missing_referenced_keys"] == []
    app_enc_file = manifest_dir / manifest["databases"]["app_db"]["file"]
    assert app_enc_file.name.endswith(".enc")
    assert app_enc_file.read_bytes()[:6] == b"SFBK01"

    # 2. Production destructive restore without --confirm-destructive is blocked,
    #    and staging restore targeting synthforge_db is blocked
    res_prod_block = _run_backup_container(
        stack,
        ["restore", "--backup-id", backup_id, "--target-env", "production"],
    )
    assert res_prod_block.returncode != 0

    res_stage_prod_block = _run_backup_container(
        stack,
        ["--app-db", "synthforge_db", "restore", "--backup-id", backup_id, "--target-env", "staging"],
    )
    assert res_stage_prod_block.returncode != 0

    # 3. Wrong encryption key fails verification/restore cleanly
    res_bad_key = _run_backup_container(
        stack,
        ["verify-pre-migration"],
        extra_env={"BACKUP_ENCRYPTION_KEY": "wrong_encryption_key"},
    )
    assert res_bad_key.returncode != 0

    # 4. Valid pre-migration verification passes
    res_pre_mig = _run_backup_container(stack, ["verify-pre-migration"])
    assert res_pre_mig.returncode == 0

    # 5. Restore into isolated staging databases & staging artifact directories
    staging_storage = stack["tmp_dir"] / "staging_storage"
    staging_mlflow = stack["tmp_dir"] / "staging_mlflow"
    staging_storage.mkdir(parents=True, exist_ok=True)
    staging_mlflow.mkdir(parents=True, exist_ok=True)

    res_restore = _run_backup_container(
        stack,
        [
            "--app-db",
            "synthforge_staging",
            "--mlflow-db",
            "mlflow_staging",
            "--storage-path",
            "/staging_storage",
            "--mlflow-artifacts-path",
            "/staging_mlflow",
            "restore",
            "--backup-id",
            backup_id,
            "--target-env",
            "staging",
        ],
        extra_vols=[
            f"{staging_storage}:/staging_storage",
            f"{staging_mlflow}:/staging_mlflow",
        ],
    )
    assert res_restore.returncode == 0, f"Restore failed:\n{res_restore.stdout}\n{res_restore.stderr}"

    # Verify restored DB records & restored files
    staging_url = f"postgresql+psycopg://synthforge:{stack['pg_pw']}@127.0.0.1:{stack['pg_port']}/synthforge_staging"
    st_engine = create_engine(staging_url)
    with st_engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar() == "5f1cd9f53b58"
        assert conn.execute(text("SELECT COUNT(*) FROM users")).scalar() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM dp_synthesis_runs")).scalar() == 1
        assert conn.execute(text("SELECT COUNT(*) FROM background_jobs")).scalar() == 1
    st_engine.dispose()

    ml_staging_url = f"postgresql+psycopg://synthforge:{stack['pg_pw']}@127.0.0.1:{stack['pg_port']}/mlflow_staging"
    ml_st_engine = create_engine(ml_staging_url)
    with ml_st_engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM experiments WHERE experiment_id = 1")).scalar() == "synthforge"
    ml_st_engine.dispose()

    assert (staging_storage / stack["ds_key"]).read_text(encoding="utf-8") == "col_a,col_b\n1,2\n"
    assert (staging_storage / stack["prep_key"]).read_text(encoding="utf-8") == "col_a,col_b\n1,2\n"
    assert (staging_storage / stack["dp_key"]).read_text(encoding="utf-8") == "col_a,col_b\n1,4\n"
    assert (staging_storage / stack["eval_key"]).read_text(encoding="utf-8") == '{"overall_score": 0.91}'
    assert (staging_mlflow / "run_1" / "metric.txt").read_text(encoding="utf-8") == "fidelity=0.95"

    # 5b. Full application recovery smoke test via FastAPI TestClient against restored staging DB + storage
    StagingSession = sessionmaker(autocommit=False, autoflush=False, bind=create_engine(staging_url))

    def _override_staging_db():
        db = StagingSession()
        try:
            yield db
        finally:
            db.close()

    orig_storage_path = settings.STORAGE_PATH
    app.dependency_overrides[get_db] = _override_staging_db
    monkeypatch.setattr(settings, "STORAGE_PATH", str(staging_storage))
    monkeypatch.setattr(
        LocalStorage,
        "get_path",
        lambda _self, storage_key: (staging_storage.resolve() / storage_key).resolve(),
    )
    try:
        with TestClient(app) as client:
            r_login = client.post(
                "/api/v1/auth/login",
                json={
                    "email": stack["seeded_ids"]["email"],
                    "password": stack["seeded_ids"]["password"],
                },
            )
            assert r_login.status_code == 200
            token = r_login.json()["access_token"]
            headers = {"Authorization": f"Bearer {token}"}

            r_ds = client.get(f"/api/v1/datasets/{stack['seeded_ids']['dataset_id']}", headers=headers)
            assert r_ds.status_code == 200
            assert r_ds.json()["name"] == "DS1"

            r_dl = client.get(
                f"/api/v1/datasets/{stack['seeded_ids']['dataset_id']}/versions/1/download",
                headers=headers,
            )
            assert r_dl.status_code == 200
            assert "col_a,col_b" in r_dl.text

            r_syn_dl = client.get(
                f"/api/v1/synthesis-runs/{stack['seeded_ids']['syn_id']}/download",
                headers=headers,
            )
            assert r_syn_dl.status_code == 200
            assert "1,3" in r_syn_dl.text

            r_dp_dl = client.get(
                f"/api/v1/dp-runs/{stack['seeded_ids']['dp_id']}/download",
                headers=headers,
            )
            assert r_dp_dl.status_code == 200
            assert "1,4" in r_dp_dl.text

            r_dp = client.get(
                f"/api/v1/datasets/{stack['seeded_ids']['dataset_id']}/versions/1/dp-budget",
                headers=headers,
            )
            assert r_dp.status_code == 200
            assert r_dp.json()["successful_releases"] == 1

            r_jobs = client.get("/api/v1/jobs/", headers=headers)
            assert r_jobs.status_code == 200
            assert len(r_jobs.json()) == 1
    finally:
        app.dependency_overrides.pop(get_db, None)
        settings.STORAGE_PATH = orig_storage_path
        StagingSession.kw["bind"].dispose()

    # 6. Failed backup (unreachable PG) preserves existing valid backup
    res_fail_bk = _run_backup_container(
        stack,
        ["--pg-host", "127.0.0.1", "--pg-port", "59999", "backup"],
    )
    assert res_fail_bk.returncode != 0
    assert (manifest_dir / "manifest.json").exists()

    # 7. Retention never deletes latest completed backup or .restore.lock/.verify.lock backup
    (manifest_dir / ".verify.lock").write_text("999\n", encoding="utf-8")
    try:
        res_prune = _run_backup_container(stack, ["prune", "--daily", "0", "--weekly", "0", "--monthly", "0"])
        assert res_prune.returncode == 0
        assert (manifest_dir / "manifest.json").exists()
    finally:
        (manifest_dir / ".verify.lock").unlink(missing_ok=True)


def test_encryption_tampering_consistency_and_migration_concurrency(backup_pg_stack, tmp_path):
    stack = backup_pg_stack

    # 1. Encryption failure checks: short key, wrong key, modified ciphertext
    plain = tmp_path / "secret.bin"
    enc = tmp_path / "secret.bin.enc"
    dec = tmp_path / "secret.bin.dec"
    plain.write_bytes(b"sensitive synthetic dataset payload")

    with pytest.raises(ValueError):
        backup_manager.encrypt_file(plain, enc, "too-short")

    backup_manager.encrypt_file(plain, enc, stack["enc_key"])
    with pytest.raises(Exception):
        backup_manager.decrypt_file(enc, dec, "wrong_encryption_key_12345")

    tampered = bytearray(enc.read_bytes())
    tampered[-1] ^= 0xFF
    enc.write_bytes(bytes(tampered))
    with pytest.raises(Exception):
        backup_manager.decrypt_file(enc, dec, stack["enc_key"])

    # 2. Manifest tampering detection: altering file_count fails verify_backup_dir
    manifests = list(stack["backup_root"].glob("*/*/*/*/manifest.json"))
    assert len(manifests) >= 1
    manifest_dir = manifests[0].parent
    orig_manifest_text = manifests[0].read_text(encoding="utf-8")
    try:
        tampered_manifest = json.loads(orig_manifest_text)
        tampered_manifest["artifacts"]["file_count"] = 999
        manifests[0].write_text(json.dumps(tampered_manifest), encoding="utf-8")
        with pytest.raises(ValueError, match="file_count"):
            backup_manager.verify_backup_dir(manifest_dir, encryption_key=stack["enc_key"])
    finally:
        manifests[0].write_text(orig_manifest_text, encoding="utf-8")

    # 3. DB-to-filesystem consistency check: missing referenced artifact fails backup closed
    missing_file = stack["storage_dir"] / stack["prep_key"]
    saved_bytes = missing_file.read_bytes()
    missing_file.unlink()
    try:
        res_inconsistent = _run_backup_container(stack, ["backup"])
        assert res_inconsistent.returncode != 0
    finally:
        missing_file.write_bytes(saved_bytes)

    # 3b. Corrupt artifact archive fails extraction BEFORE touching target storage
    sentinel_dir = tmp_path / "untouched_storage"
    sentinel_dir.mkdir()
    sentinel_file = sentinel_dir / "keep_me.txt"
    sentinel_file.write_text("intact", encoding="utf-8")
    art_enc_path = manifest_dir / json.loads(orig_manifest_text)["artifacts"]["archive_file"]
    orig_art_bytes = art_enc_path.read_bytes()
    try:
        corrupt_art = bytearray(orig_art_bytes)
        corrupt_art[-5] ^= 0xAA
        art_enc_path.write_bytes(bytes(corrupt_art))
        res_bad_restore = _run_backup_container(
            stack,
            [
                "--app-db",
                "synthforge_staging",
                "--mlflow-db",
                "mlflow_staging",
                "--storage-path",
                "/untouched_storage",
                "--mlflow-artifacts-path",
                "/untouched_storage",
                "restore",
                "--backup-id",
                json.loads(orig_manifest_text)["backup_id"],
                "--target-env",
                "staging",
            ],
            extra_vols=[f"{sentinel_dir}:/untouched_storage"],
        )
        assert res_bad_restore.returncode != 0
        assert sentinel_file.read_text(encoding="utf-8") == "intact"
    finally:
        art_enc_path.write_bytes(orig_art_bytes)

    # 4. Migration advisory lock blocks concurrent migrate.py execution
    mig_db_url = f"postgresql+psycopg://synthforge:{stack['pg_pw']}@127.0.0.1:{stack['pg_port']}/synthforge_mig_test"
    lock_eng = create_engine(mig_db_url)
    with lock_eng.connect() as lock_conn:
        assert lock_conn.execute(text("SELECT pg_try_advisory_lock(440044)")).scalar() is True
        env = os.environ.copy()
        env.update(
            {
                "DATABASE_URL": mig_db_url,
                "BACKUP_ROOT": str(stack["backup_root"]),
                "BACKUP_ENCRYPTION_KEY": stack["enc_key"],
                "MIGRATION_ALLOW_WITHOUT_BACKUP": "false",
            }
        )
        res_concurrent = subprocess.run(
            [str(BACKEND_DIR / "venv" / "Scripts" / "python.exe"), str(REPO_ROOT / "infra" / "backup" / "migrate.py")],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert res_concurrent.returncode != 0
        lock_conn.execute(text("SELECT pg_advisory_unlock(440044)"))
    lock_eng.dispose()


def test_lock_prevents_concurrent_backup_and_migration_guard_blocks_without_backup(backup_pg_stack, tmp_path):
    stack = backup_pg_stack
    lock_file = tmp_path / ".backup.lock"
    with backup_manager.acquire_lock(lock_file):
        with pytest.raises(RuntimeError):
            with backup_manager.acquire_lock(lock_file):
                pass

    # Pre-migration guard blocks when backup root is empty
    empty_bk = tmp_path / "empty_backups"
    empty_bk.mkdir()
    with pytest.raises(RuntimeError):
        migrate_runner.verify_latest_backup(empty_bk, stack["enc_key"], allow_without_backup=False)

    # Fresh database migration succeeds when valid backup exists and upgrades to head
    mig_db_url = f"postgresql+psycopg://synthforge:{stack['pg_pw']}@127.0.0.1:{stack['pg_port']}/synthforge_mig_test"
    env = os.environ.copy()
    env.update(
        {
            "DATABASE_URL": mig_db_url,
            "BACKUP_ROOT": str(stack["backup_root"]),
            "BACKUP_ENCRYPTION_KEY": stack["enc_key"],
            "MIGRATION_ALLOW_WITHOUT_BACKUP": "false",
        }
    )
    res_mig = subprocess.run(
        [str(BACKEND_DIR / "venv" / "Scripts" / "python.exe"), str(REPO_ROOT / "infra" / "backup" / "migrate.py")],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res_mig.returncode == 0, f"migrate.py failed:\n{res_mig.stdout}\n{res_mig.stderr}"
    eng = create_engine(mig_db_url)
    with eng.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar() == "5f1cd9f53b58"
    eng.dispose()
