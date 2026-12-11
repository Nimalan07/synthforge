#!/usr/bin/env python3
"""SYNTHFORGE Backup, Integrity Verification, Retention, Pre-Migration Guard & Restore CLI."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from typing import Any

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("synthforge.backup")

BACKUP_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
ENC_MAGIC = b"SFBK01"
PBKDF2_ITERATIONS = 600_000
MIN_PASSPHRASE_LEN = 12
EXCLUDED_FILE_PATTERNS = (".tmp", ".part", ".pyc")
EXCLUDED_DIR_NAMES = {"__pycache__", ".git"}

ARTIFACT_KEY_QUERIES: tuple[tuple[str, str], ...] = (
    ("datasets", "SELECT storage_key FROM datasets WHERE storage_key IS NOT NULL"),
    ("dataset_versions", "SELECT storage_key FROM dataset_versions WHERE storage_key IS NOT NULL"),
    ("preprocessing_runs", "SELECT output_storage_key FROM preprocessing_runs WHERE output_storage_key IS NOT NULL"),
    ("synthesis_runs", "SELECT artifact_key FROM synthesis_runs WHERE artifact_key IS NOT NULL"),
    ("dp_synthesis_runs", "SELECT artifact_key FROM dp_synthesis_runs WHERE artifact_key IS NOT NULL"),
    ("evaluation_runs", "SELECT report_key FROM evaluation_runs WHERE report_key IS NOT NULL"),
)

REQUIRED_APP_TABLES = (
    "alembic_version",
    "users",
    "organizations",
    "projects",
    "datasets",
    "dataset_versions",
    "synthesis_runs",
    "dp_synthesis_runs",
    "background_jobs",
)


def _derive_aes_key(raw_key: str, salt: bytes) -> bytes:
    """Derive a 32-byte AES-256 key using PBKDF2-HMAC-SHA256 with a per-file salt."""
    clean = (raw_key or "").strip()
    if len(clean) < MIN_PASSPHRASE_LEN:
        raise ValueError(
            f"BACKUP_ENCRYPTION_KEY must be at least {MIN_PASSPHRASE_LEN} characters"
        )
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(clean.encode("utf-8"))


def encrypt_file(src: Path, dst: Path, key_material: str) -> None:
    salt = secrets.token_bytes(16)
    nonce = secrets.token_bytes(12)
    key = _derive_aes_key(key_material, salt)
    aesgcm = AESGCM(key)
    plaintext = src.read_bytes()
    ciphertext = aesgcm.encrypt(nonce, plaintext, ENC_MAGIC)
    dst.write_bytes(ENC_MAGIC + salt + nonce + ciphertext)
    os.chmod(dst, 0o600)


def decrypt_file(src: Path, dst: Path, key_material: str) -> None:
    blob = src.read_bytes()
    header_len = len(ENC_MAGIC) + 16 + 12
    if len(blob) < header_len + 16 or blob[: len(ENC_MAGIC)] != ENC_MAGIC:
        raise ValueError(f"Encrypted file {src.name} has invalid header or is truncated")
    salt = blob[len(ENC_MAGIC) : len(ENC_MAGIC) + 16]
    nonce = blob[len(ENC_MAGIC) + 16 : header_len]
    ciphertext = blob[header_len:]
    key = _derive_aes_key(key_material, salt)
    aesgcm = AESGCM(key)
    plaintext = aesgcm.decrypt(nonce, ciphertext, ENC_MAGIC)
    dst.write_bytes(plaintext)
    os.chmod(dst, 0o600)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


@contextmanager
def acquire_lock(lock_path: Path):
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    fd: int | None = None
    try:
        fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        os.close(fd)
        fd = None
        yield
    except FileExistsError as exc:
        raise RuntimeError(f"Another backup/maintenance operation holds lock {lock_path.name}") from exc
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        try:
            lock_path.unlink(missing_ok=True)
        except OSError:
            pass


def _pg_env(pg_password: str | None) -> dict[str, str]:
    env = os.environ.copy()
    if pg_password:
        env["PGPASSWORD"] = pg_password
    return env


def _run_pg_cmd(cmd: list[str], pg_password: str | None) -> subprocess.CompletedProcess[str]:
    res = subprocess.run(
        cmd,
        env=_pg_env(pg_password),
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        raise RuntimeError(f"Command {' '.join(cmd[:2])} failed (exit {res.returncode}): {res.stderr.strip()}")
    return res


def _psql_scalar(
    host: str,
    port: int,
    user: str,
    db: str,
    sql: str,
    pg_password: str | None,
) -> list[str]:
    cmd = [
        "psql",
        "-h",
        host,
        "-p",
        str(port),
        "-U",
        user,
        "-d",
        db,
        "-At",
        "-c",
        sql,
    ]
    res = _run_pg_cmd(cmd, pg_password)
    return [line.strip() for line in res.stdout.splitlines() if line.strip()]


def _collect_directory_files(root: Path, category: str) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    if not root.exists():
        return entries
    resolved_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(resolved_root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDED_DIR_NAMES)
        current_dir = Path(dirpath)
        for fname in sorted(filenames):
            if fname.endswith(EXCLUDED_FILE_PATTERNS):
                continue
            fpath = current_dir / fname
            if fpath.is_symlink():
                target = fpath.resolve()
                if not target.is_relative_to(resolved_root):
                    raise ValueError(f"Refusing symlink escaping {category} root: {fname}")
                continue
            rel = fpath.relative_to(resolved_root).as_posix()
            entries.append(
                {
                    "category": category,
                    "relative_path": rel,
                    "size_bytes": fpath.stat().st_size,
                    "sha256": sha256_file(fpath),
                    "source_path": fpath,
                }
            )
    return entries


def _safe_extract_tar(tar_path: Path, dest_dir: Path) -> None:
    resolved_dest = dest_dir.resolve()
    resolved_dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(tar_path, "r:gz") as tf:
        for member in tf.getmembers():
            if member.issym() or member.islnk():
                raise ValueError(f"Refusing link entry in archive: {member.name}")
            target = (resolved_dest / member.name).resolve()
            if not target.is_relative_to(resolved_dest):
                raise ValueError(f"Refusing archive path traversal: {member.name}")
        tf.extractall(resolved_dest)


def _write_status(backup_root: Path, payload: dict[str, Any]) -> None:
    status_path = backup_root / ".status.json"
    tmp_path = backup_root / ".status.json.tmp"
    tmp_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    os.replace(tmp_path, status_path)


def _find_all_manifests(backup_root: Path) -> list[tuple[Path, dict[str, Any]]]:
    found: list[tuple[Path, dict[str, Any]]] = []
    if not backup_root.exists():
        return found
    for manifest_path in sorted(backup_root.glob("*/*/*/*/manifest.json")):
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, dict) and BACKUP_ID_RE.match(str(data.get("backup_id", ""))):
                found.append((manifest_path.parent, data))
        except Exception:
            continue
    found.sort(key=lambda item: item[1].get("created_at", ""))
    return found


def verify_backup_dir(backup_dir: Path, encryption_key: str | None = None) -> dict[str, Any]:
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.exists():
        raise FileNotFoundError(f"Manifest missing in {backup_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "completed":
        raise ValueError(f"Backup {manifest.get('backup_id')} status is not completed")

    encrypted = bool(manifest.get("encrypted"))
    if encrypted and not encryption_key:
        raise ValueError("BACKUP_ENCRYPTION_KEY is required to verify/restore encrypted backup")

    checksums: dict[str, str] = manifest.get("checksums", {})
    if not checksums:
        raise ValueError("Manifest contains no file checksums")

    artifacts_meta = manifest.get("artifacts", {})
    artifact_files = artifacts_meta.get("files", [])
    if artifacts_meta.get("file_count") != len(artifact_files):
        raise ValueError("Manifest artifact file_count mismatch (possible tampering)")
    if artifacts_meta.get("missing_referenced_keys"):
        raise ValueError("Manifest reports missing DB-referenced artifact keys")

    for rel_name, expected_hash in checksums.items():
        fpath = (backup_dir / rel_name).resolve()
        if not fpath.is_relative_to(backup_dir.resolve()):
            raise ValueError(f"Invalid manifest path: {rel_name}")
        if not fpath.exists() or fpath.stat().st_size == 0:
            raise ValueError(f"Backup file missing or empty: {rel_name}")
        actual_hash = sha256_file(fpath)
        if actual_hash != expected_hash:
            raise ValueError(f"Checksum mismatch for {rel_name}")

    # Verify custom-format dumps with pg_restore --list (decrypting to temp if encrypted)
    with tempfile.TemporaryDirectory() as tmp_str:
        tmp_dir = Path(tmp_str)
        for db_key in ("app_db", "mlflow_db"):
            db_meta = manifest["databases"][db_key]
            stored_file = backup_dir / db_meta["file"]
            if encrypted:
                plain_dump = tmp_dir / f"{db_key}.dump"
                decrypt_file(stored_file, plain_dump, encryption_key or "")
            else:
                plain_dump = stored_file
            _run_pg_cmd(["pg_restore", "--list", str(plain_dump)], pg_password=None)

    return manifest


def cmd_backup(args: argparse.Namespace) -> int:
    start = time.monotonic()
    backup_root = Path(args.backup_root).resolve()
    backup_root.mkdir(parents=True, exist_ok=True)

    is_prod = (os.getenv("APP_ENV", "development").strip().lower() == "production")
    encryption_key = (args.encryption_key if args.encryption_key is not None else os.getenv("BACKUP_ENCRYPTION_KEY", "")).strip()
    allow_unencrypted = args.allow_unencrypted or (os.getenv("ALLOW_UNENCRYPTED_BACKUPS", "").lower() == "true")
    if is_prod and not encryption_key and not allow_unencrypted:
        raise RuntimeError("BACKUP_ENCRYPTION_KEY is required in production")

    now = datetime.now(timezone.utc)
    backup_id = f"{now.strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
    final_dir = backup_root / now.strftime("%Y") / now.strftime("%m") / now.strftime("%d") / backup_id
    if final_dir.exists():
        raise FileExistsError(f"Refusing to overwrite existing backup directory {backup_id}")

    staging_root = backup_root / ".staging"
    staging_dir = staging_root / backup_id

    logger.info("Starting backup %s for databases %s, %s", backup_id, args.app_db, args.mlflow_db)

    try:
        with acquire_lock(backup_root / ".backup.lock"):
            staging_dir.mkdir(parents=True, exist_ok=False)

            pg_password = args.pg_password if args.pg_password is not None else os.getenv("POSTGRES_PASSWORD", "")

            # 1. PostgreSQL custom-format dumps + roles
            app_dump = staging_dir / "synthforge_db.dump"
            mlflow_dump = staging_dir / "mlflow_db.dump"
            roles_sql = staging_dir / "roles.sql"

            _run_pg_cmd(
                [
                    "pg_dump",
                    "-h",
                    args.pg_host,
                    "-p",
                    str(args.pg_port),
                    "-U",
                    args.pg_user,
                    "-d",
                    args.app_db,
                    "--format=custom",
                    "--file",
                    str(app_dump),
                ],
                pg_password,
            )
            _run_pg_cmd(
                [
                    "pg_dump",
                    "-h",
                    args.pg_host,
                    "-p",
                    str(args.pg_port),
                    "-U",
                    args.pg_user,
                    "-d",
                    args.mlflow_db,
                    "--format=custom",
                    "--file",
                    str(mlflow_dump),
                ],
                pg_password,
            )
            _run_pg_cmd(
                [
                    "pg_dumpall",
                    "-h",
                    args.pg_host,
                    "-p",
                    str(args.pg_port),
                    "-U",
                    args.pg_user,
                    "--roles-only",
                    "--file",
                    str(roles_sql),
                ],
                pg_password,
            )

            for dump_file in (app_dump, mlflow_dump):
                if not dump_file.exists() or dump_file.stat().st_size == 0:
                    raise RuntimeError(f"Generated dump {dump_file.name} is empty")
                _run_pg_cmd(["pg_restore", "--list", str(dump_file)], pg_password=None)

            pg_version_rows = _psql_scalar(
                args.pg_host, args.pg_port, args.pg_user, args.app_db, "SELECT version();", pg_password
            )
            app_alembic = _psql_scalar(
                args.pg_host,
                args.pg_port,
                args.pg_user,
                args.app_db,
                "SELECT version_num FROM alembic_version LIMIT 1;",
                pg_password,
            )
            mlflow_alembic = _psql_scalar(
                args.pg_host,
                args.pg_port,
                args.pg_user,
                args.mlflow_db,
                "SELECT version_num FROM alembic_version LIMIT 1;",
                pg_password,
            )

            # Query DB-referenced storage keys at backup boundary
            referenced_keys: set[str] = set()
            for _tbl, query in ARTIFACT_KEY_QUERIES:
                try:
                    for key in _psql_scalar(args.pg_host, args.pg_port, args.pg_user, args.app_db, query, pg_password):
                        referenced_keys.add(key)
                except RuntimeError:
                    # Table may not exist on minimal test schemas
                    pass

            # 2. Snapshot persistent filesystem artifacts into staging BEFORE hashing/archiving
            # so live modifications during backup cannot cause hash/archive mismatches.
            snapshot_dir = staging_dir / "_snapshot"
            storage_snap = snapshot_dir / "storage"
            mlflow_snap = snapshot_dir / "mlflow"
            storage_snap.mkdir(parents=True, exist_ok=True)
            mlflow_snap.mkdir(parents=True, exist_ok=True)

            raw_storage_entries = _collect_directory_files(Path(args.storage_path), "app_storage")
            for entry in raw_storage_entries:
                src = entry["source_path"]
                pre_stat = src.stat()
                dst = (storage_snap / entry["relative_path"]).resolve()
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                post_stat = src.stat()
                if (pre_stat.st_size, pre_stat.st_mtime_ns) != (post_stat.st_size, post_stat.st_mtime_ns):
                    raise RuntimeError(f"Artifact modified concurrently during backup: {entry['relative_path']}")

            raw_mlflow_entries = _collect_directory_files(Path(args.mlflow_artifacts_path), "mlflow_artifacts")
            for entry in raw_mlflow_entries:
                src = entry["source_path"]
                pre_stat = src.stat()
                dst = (mlflow_snap / entry["relative_path"]).resolve()
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                post_stat = src.stat()
                if (pre_stat.st_size, pre_stat.st_mtime_ns) != (post_stat.st_size, post_stat.st_mtime_ns):
                    raise RuntimeError(f"MLflow artifact modified concurrently during backup: {entry['relative_path']}")

            # Hash the immutable staging snapshot and enforce DB-to-filesystem consistency
            storage_entries = _collect_directory_files(storage_snap, "app_storage")
            mlflow_entries = _collect_directory_files(mlflow_snap, "mlflow_artifacts")
            present_storage_keys = {e["relative_path"] for e in storage_entries}
            missing_referenced_keys = sorted(referenced_keys - present_storage_keys)
            if missing_referenced_keys:
                raise RuntimeError(
                    f"Inconsistent backup boundary: {len(missing_referenced_keys)} DB-referenced artifact key(s) missing from storage"
                )

            artifacts_tar = staging_dir / "artifacts.tar.gz"
            with tarfile.open(artifacts_tar, "w:gz") as tf:
                for entry in storage_entries:
                    tf.add(entry["source_path"], arcname=f"storage/{entry['relative_path']}")
                for entry in mlflow_entries:
                    tf.add(entry["source_path"], arcname=f"mlflow/{entry['relative_path']}")
            shutil.rmtree(snapshot_dir, ignore_errors=True)

            # 3. Encrypt artifacts & dumps if encryption_key is provided
            encrypted = bool(encryption_key)
            stored_files: dict[str, Path] = {}
            if encrypted:
                for name, src_path in (
                    ("app_db", app_dump),
                    ("mlflow_db", mlflow_dump),
                    ("roles", roles_sql),
                    ("artifacts", artifacts_tar),
                ):
                    enc_path = staging_dir / f"{src_path.name}.enc"
                    encrypt_file(src_path, enc_path, encryption_key)
                    src_path.unlink()
                    stored_files[name] = enc_path
            else:
                stored_files = {
                    "app_db": app_dump,
                    "mlflow_db": mlflow_dump,
                    "roles": roles_sql,
                    "artifacts": artifacts_tar,
                }

            checksums = {p.name: sha256_file(p) for p in stored_files.values()}

            artifact_manifest_entries = [
                {
                    "category": e["category"],
                    "relative_path": e["relative_path"],
                    "size_bytes": e["size_bytes"],
                    "sha256": e["sha256"],
                }
                for e in (*storage_entries, *mlflow_entries)
            ]

            manifest: dict[str, Any] = {
                "backup_id": backup_id,
                "created_at": now.isoformat(),
                "status": "completed",
                "format": "pg_custom+tar_gz",
                "encrypted": encrypted,
                "encryption_algorithm": "AES-256-GCM" if encrypted else None,
                "encryption_kdf": f"PBKDF2-HMAC-SHA256 ({PBKDF2_ITERATIONS})" if encrypted else None,
                "encryption_key_version": os.getenv("BACKUP_KEY_VERSION", "v1") if encrypted else None,
                "postgres_version": pg_version_rows[0] if pg_version_rows else "unknown",
                "databases": {
                    "app_db": {
                        "name": args.app_db,
                        "file": stored_files["app_db"].name,
                        "size_bytes": stored_files["app_db"].stat().st_size,
                        "alembic_revision": app_alembic[0] if app_alembic else None,
                    },
                    "mlflow_db": {
                        "name": args.mlflow_db,
                        "file": stored_files["mlflow_db"].name,
                        "size_bytes": stored_files["mlflow_db"].stat().st_size,
                        "alembic_revision": mlflow_alembic[0] if mlflow_alembic else None,
                    },
                    "roles": {
                        "file": stored_files["roles"].name,
                        "size_bytes": stored_files["roles"].stat().st_size,
                    },
                },
                "artifacts": {
                    "archive_file": stored_files["artifacts"].name,
                    "archive_size_bytes": stored_files["artifacts"].stat().st_size,
                    "file_count": len(artifact_manifest_entries),
                    "referenced_db_keys_count": len(referenced_keys),
                    "missing_referenced_keys": missing_referenced_keys,
                    "files": artifact_manifest_entries,
                },
                "checksums": checksums,
                "duration_seconds": round(time.monotonic() - start, 3),
            }

            (staging_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")

            # Verify integrity before promoting from staging
            verify_backup_dir(staging_dir, encryption_key=encryption_key or None)

            final_dir.parent.mkdir(parents=True, exist_ok=True)
            os.replace(staging_dir, final_dir)

            _write_status(
                backup_root,
                {
                    "last_backup_id": backup_id,
                    "last_status": "completed",
                    "last_completed_at": now.isoformat(),
                    "duration_seconds": manifest["duration_seconds"],
                    "encrypted": encrypted,
                },
            )
            logger.info("Backup %s completed and verified in %.2fs", backup_id, manifest["duration_seconds"])
            return 0
    except Exception as exc:
        logger.error("Backup %s failed: %s", backup_id, exc)
        shutil.rmtree(staging_dir, ignore_errors=True)
        _write_status(
            backup_root,
            {
                "last_backup_id": backup_id,
                "last_status": "failed",
                "failed_at": datetime.now(timezone.utc).isoformat(),
                "error": str(exc),
            },
        )
        return 1


def cmd_prune(args: argparse.Namespace) -> int:
    backup_root = Path(args.backup_root).resolve()
    now = datetime.now(timezone.utc)
    manifests = _find_all_manifests(backup_root)
    completed = [(d, m) for d, m in manifests if m.get("status") == "completed"]
    if len(completed) <= 1:
        logger.info("Retention skipped: 0 or 1 completed backups present (latest always preserved)")
        return 0

    latest_dir = completed[-1][0]
    daily_cutoff = now - timedelta(days=args.daily)
    weekly_cutoff = now - timedelta(weeks=args.weekly)
    monthly_cutoff = now - timedelta(days=args.monthly * 30)

    keep_dirs: set[Path] = {latest_dir}
    weekly_buckets: set[tuple[int, int]] = set()
    monthly_buckets: set[tuple[int, int]] = set()

    for bdir, meta in reversed(completed):
        created = datetime.fromisoformat(meta["created_at"])
        if created >= daily_cutoff:
            keep_dirs.add(bdir)
        elif created >= weekly_cutoff:
            iso = created.isocalendar()
            bucket = (iso.year, iso.week)
            if bucket not in weekly_buckets:
                weekly_buckets.add(bucket)
                keep_dirs.add(bdir)
        elif created >= monthly_cutoff:
            mbucket = (created.year, created.month)
            if mbucket not in monthly_buckets:
                monthly_buckets.add(mbucket)
                keep_dirs.add(bdir)

    deleted_ids: list[str] = []
    with acquire_lock(backup_root / ".retention.lock"):
        for bdir, meta in completed:
            if bdir in keep_dirs:
                continue
            if (bdir / ".restore.lock").exists() or (bdir / ".verify.lock").exists():
                logger.warning("Skipping retention for backup %s: active restore/verify lock present", meta["backup_id"])
                continue
            if args.dry_run:
                logger.info("[DRY-RUN] Would delete expired backup %s", meta["backup_id"])
            else:
                shutil.rmtree(bdir)
                deleted_ids.append(meta["backup_id"])
                logger.info("Deleted expired backup %s", meta["backup_id"])
    return 0


def cmd_verify_pre_migration(args: argparse.Namespace) -> int:
    backup_root = Path(args.backup_root).resolve()
    if args.allow_without_backup or os.getenv("MIGRATION_ALLOW_WITHOUT_BACKUP", "").lower() == "true":
        logger.warning("Pre-migration backup verification bypassed via explicit emergency override")
        return 0

    encryption_key = (args.encryption_key if args.encryption_key is not None else os.getenv("BACKUP_ENCRYPTION_KEY", "")).strip()
    manifests = [(d, m) for d, m in _find_all_manifests(backup_root) if m.get("status") == "completed"]
    if not manifests:
        logger.error("No completed backups found in %s; blocking migration", backup_root)
        return 1

    latest_dir, latest_meta = manifests[-1]
    try:
        verify_backup_dir(latest_dir, encryption_key=encryption_key or None)
    except Exception as exc:
        logger.error("Latest backup %s failed integrity verification: %s", latest_meta.get("backup_id"), exc)
        return 1

    logger.info("Verified pre-migration recovery point: %s", latest_meta["backup_id"])
    return 0


def cmd_restore(args: argparse.Namespace) -> int:
    if not BACKUP_ID_RE.match(args.backup_id):
        raise ValueError(f"Invalid backup ID format: {args.backup_id}")

    backup_root = Path(args.backup_root).resolve()
    matches = [d for d, m in _find_all_manifests(backup_root) if m.get("backup_id") == args.backup_id]
    if not matches:
        raise FileNotFoundError(f"Backup {args.backup_id} not found")
    backup_dir = matches[0]

    if args.target_env == "staging" and (args.app_db == "synthforge_db" or args.mlflow_db == "mlflow_db"):
        raise PermissionError("Staging restore must target isolated staging databases, not synthforge_db or mlflow_db")
    if args.target_env == "production" and not args.confirm_destructive:
        raise PermissionError("Refusing destructive restore onto production without --confirm-destructive")

    encryption_key = (args.encryption_key if args.encryption_key is not None else os.getenv("BACKUP_ENCRYPTION_KEY", "")).strip()
    manifest = verify_backup_dir(backup_dir, encryption_key=encryption_key or None)
    if args.dry_run:
        logger.info("[DRY-RUN] Backup %s verified and ready to restore to %s", args.backup_id, args.target_env)
        return 0

    pg_password = args.pg_password if args.pg_password is not None else os.getenv("POSTGRES_PASSWORD", "")
    restore_lock = backup_dir / ".restore.lock"
    restore_lock.write_text(f"{os.getpid()}\n", encoding="utf-8")

    try:
        with tempfile.TemporaryDirectory() as tmp_str:
            tmp_dir = Path(tmp_str)
            os.chmod(tmp_dir, 0o700)

            encrypted = bool(manifest.get("encrypted"))
            app_src = backup_dir / manifest["databases"]["app_db"]["file"]
            mlflow_src = backup_dir / manifest["databases"]["mlflow_db"]["file"]
            art_src = backup_dir / manifest["artifacts"]["archive_file"]

            if encrypted:
                app_dump = tmp_dir / "synthforge_db.dump"
                mlflow_dump = tmp_dir / "mlflow_db.dump"
                art_tar = tmp_dir / "artifacts.tar.gz"
                decrypt_file(app_src, app_dump, encryption_key)
                decrypt_file(mlflow_src, mlflow_dump, encryption_key)
                decrypt_file(art_src, art_tar, encryption_key)
            else:
                app_dump = app_src
                mlflow_dump = mlflow_src
                art_tar = art_src

            # Extract and verify all artifact checksums in isolated temp dir BEFORE touching target storage
            extract_dir = tmp_dir / "extracted"
            _safe_extract_tar(art_tar, extract_dir)
            extracted_storage = extract_dir / "storage"
            extracted_mlflow = extract_dir / "mlflow"
            for fmeta in manifest["artifacts"]["files"]:
                ext_base = extracted_storage if fmeta["category"] == "app_storage" else extracted_mlflow
                ext_file = (ext_base / fmeta["relative_path"]).resolve()
                if not ext_file.is_relative_to(ext_base.resolve()) or not ext_file.exists():
                    raise RuntimeError(f"Extracted artifact missing: {fmeta['relative_path']}")
                if sha256_file(ext_file) != fmeta["sha256"]:
                    raise RuntimeError(f"Extracted artifact checksum mismatch: {fmeta['relative_path']}")

            # Restore app_db and mlflow_db transactionally (--single-transaction rolls back on mid-restore failure)
            _run_pg_cmd(
                [
                    "pg_restore",
                    "--single-transaction",
                    "--clean",
                    "--if-exists",
                    "--no-owner",
                    "--no-privileges",
                    "-h",
                    args.pg_host,
                    "-p",
                    str(args.pg_port),
                    "-U",
                    args.pg_user,
                    "-d",
                    args.app_db,
                    str(app_dump),
                ],
                pg_password,
            )
            _run_pg_cmd(
                [
                    "pg_restore",
                    "--single-transaction",
                    "--clean",
                    "--if-exists",
                    "--no-owner",
                    "--no-privileges",
                    "-h",
                    args.pg_host,
                    "-p",
                    str(args.pg_port),
                    "-U",
                    args.pg_user,
                    "-d",
                    args.mlflow_db,
                    str(mlflow_dump),
                ],
                pg_password,
            )

            storage_target = Path(args.storage_path).resolve()
            mlflow_target = Path(args.mlflow_artifacts_path).resolve()
            storage_target.mkdir(parents=True, exist_ok=True)
            mlflow_target.mkdir(parents=True, exist_ok=True)

            if extracted_storage.exists():
                shutil.copytree(extracted_storage, storage_target, dirs_exist_ok=True)
            if extracted_mlflow.exists():
                shutil.copytree(extracted_mlflow, mlflow_target, dirs_exist_ok=True)

            # Post-restore validation: checksums of restored artifacts + DB tables + artifact keys
            for fmeta in manifest["artifacts"]["files"]:
                base = storage_target if fmeta["category"] == "app_storage" else mlflow_target
                restored_file = (base / fmeta["relative_path"]).resolve()
                if not restored_file.is_relative_to(base) or not restored_file.exists():
                    raise RuntimeError(f"Restored artifact missing: {fmeta['relative_path']}")
                if sha256_file(restored_file) != fmeta["sha256"]:
                    raise RuntimeError(f"Restored artifact checksum mismatch: {fmeta['relative_path']}")

            tables = set(
                _psql_scalar(
                    args.pg_host,
                    args.pg_port,
                    args.pg_user,
                    args.app_db,
                    "SELECT tablename FROM pg_tables WHERE schemaname = 'public';",
                    pg_password,
                )
            )
            if not args.skip_schema_check:
                missing_tables = [t for t in REQUIRED_APP_TABLES if t not in tables]
                if missing_tables:
                    raise RuntimeError(f"Restored app_db missing required tables: {missing_tables}")

            for _tbl, query in ARTIFACT_KEY_QUERIES:
                try:
                    for key in _psql_scalar(args.pg_host, args.pg_port, args.pg_user, args.app_db, query, pg_password):
                        resolved = (storage_target / key).resolve()
                        if not resolved.is_relative_to(storage_target) or not resolved.exists():
                            raise RuntimeError(f"Restored DB references missing artifact key: {key}")
                except RuntimeError as exc:
                    if "does not exist" in str(exc):
                        continue
                    raise

        logger.info("Restore of %s to %s (%s, %s) completed and verified", args.backup_id, args.target_env, args.app_db, args.mlflow_db)
        return 0
    finally:
        restore_lock.unlink(missing_ok=True)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="SYNTHFORGE Backup & Restore Manager")
    p.add_argument("--backup-root", default=os.getenv("BACKUP_ROOT", "/backups"))
    p.add_argument("--pg-host", default=os.getenv("PGHOST", "postgres"))
    p.add_argument("--pg-port", type=int, default=int(os.getenv("PGPORT", "5432")))
    p.add_argument("--pg-user", default=os.getenv("PGUSER", os.getenv("POSTGRES_USER", "synthforge")))
    p.add_argument("--pg-password", default=None)
    p.add_argument("--app-db", default=os.getenv("POSTGRES_DB", "synthforge_db"))
    p.add_argument("--mlflow-db", default=os.getenv("MLFLOW_DB_NAME", "mlflow_db"))
    p.add_argument("--storage-path", default=os.getenv("STORAGE_PATH", "/app/storage"))
    p.add_argument("--mlflow-artifacts-path", default=os.getenv("MLFLOW_DEFAULT_ARTIFACT_ROOT", "/mlflow/artifacts"))
    p.add_argument("--encryption-key", default=None)

    sub = p.add_subparsers(dest="command", required=True)

    b = sub.add_parser("backup")
    b.add_argument("--allow-unencrypted", action="store_true")
    b.set_defaults(func=cmd_backup)

    pr = sub.add_parser("prune")
    pr.add_argument("--daily", type=int, default=7)
    pr.add_argument("--weekly", type=int, default=4)
    pr.add_argument("--monthly", type=int, default=6)
    pr.add_argument("--dry-run", action="store_true")
    pr.set_defaults(func=cmd_prune)

    pm = sub.add_parser("verify-pre-migration")
    pm.add_argument("--allow-without-backup", action="store_true")
    pm.set_defaults(func=cmd_verify_pre_migration)

    rs = sub.add_parser("restore")
    rs.add_argument("--backup-id", required=True)
    rs.add_argument("--target-env", choices=("staging", "production"), required=True)
    rs.add_argument("--confirm-destructive", action="store_true")
    rs.add_argument("--dry-run", action="store_true")
    rs.add_argument("--skip-schema-check", action="store_true")
    rs.set_defaults(func=cmd_restore)

    return p


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
