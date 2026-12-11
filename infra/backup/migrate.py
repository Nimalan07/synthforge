#!/usr/bin/env python3
"""Pre-migration backup verification and safe Alembic upgrade runner."""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import sys

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from sqlalchemy import create_engine, text

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger("synthforge.migrate")

BACKUP_ID_RE = re.compile(r"^[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}$")
ENC_MAGIC = b"SFBK01"
PBKDF2_ITERATIONS = 600_000
MIGRATION_ADVISORY_LOCK_ID = 440044


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_latest_backup(backup_root: Path, encryption_key: str, allow_without_backup: bool) -> str | None:
    if allow_without_backup:
        logger.warning("Pre-migration backup requirement bypassed via MIGRATION_ALLOW_WITHOUT_BACKUP=true")
        return None

    manifests: list[tuple[Path, dict]] = []
    if backup_root.exists():
        for mp in sorted(backup_root.glob("*/*/*/*/manifest.json")):
            try:
                data = json.loads(mp.read_text(encoding="utf-8"))
                if data.get("status") == "completed" and BACKUP_ID_RE.match(str(data.get("backup_id", ""))):
                    manifests.append((mp.parent, data))
            except Exception:
                continue

    manifests.sort(key=lambda item: item[1].get("created_at", ""))
    if not manifests:
        raise RuntimeError(f"No verified completed backup found in {backup_root}; blocking migration")

    latest_dir, meta = manifests[-1]
    verify_lock = latest_dir / ".verify.lock"
    verify_lock_created = False
    try:
        try:
            verify_lock.write_text(f"{os.getpid()}\n", encoding="utf-8")
            verify_lock_created = True
        except OSError:
            # backup_data may be mounted read-only in migrate container; proceed with verification
            pass

        checksums: dict[str, str] = meta.get("checksums", {})
        if not checksums:
            raise RuntimeError("Latest backup manifest has no checksums")

        for rel_name, expected in checksums.items():
            fpath = (latest_dir / rel_name).resolve()
            if not fpath.is_relative_to(latest_dir.resolve()) or not fpath.exists() or fpath.stat().st_size == 0:
                raise RuntimeError(f"Backup file missing or empty: {rel_name}")
            if _sha256_file(fpath) != expected:
                raise RuntimeError(f"Backup checksum mismatch for {rel_name}")

        if meta.get("encrypted"):
            clean_key = encryption_key.strip()
            if len(clean_key) < 12:
                raise RuntimeError("BACKUP_ENCRYPTION_KEY is required (min 12 chars) to verify encrypted recovery point")
            app_enc = latest_dir / meta["databases"]["app_db"]["file"]
            blob = app_enc.read_bytes()
            header_len = len(ENC_MAGIC) + 16 + 12
            if len(blob) < header_len + 16 or blob[: len(ENC_MAGIC)] != ENC_MAGIC:
                raise RuntimeError("Encrypted app_db dump has invalid header or is truncated")
            salt = blob[len(ENC_MAGIC) : len(ENC_MAGIC) + 16]
            nonce = blob[len(ENC_MAGIC) + 16 : header_len]
            ciphertext = blob[header_len:]
            key = PBKDF2HMAC(
                algorithm=hashes.SHA256(),
                length=32,
                salt=salt,
                iterations=PBKDF2_ITERATIONS,
            ).derive(clean_key.encode("utf-8"))
            AESGCM(key).decrypt(nonce, ciphertext, ENC_MAGIC)

        return str(meta["backup_id"])
    finally:
        if verify_lock_created:
            verify_lock.unlink(missing_ok=True)


def main() -> int:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        logger.error("DATABASE_URL is required")
        return 1

    backup_root = Path(os.getenv("BACKUP_ROOT", "/backups")).resolve()
    encryption_key = os.getenv("BACKUP_ENCRYPTION_KEY", "")
    allow_without_backup = os.getenv("MIGRATION_ALLOW_WITHOUT_BACKUP", "").strip().lower() == "true"

    # 1. Verify pre-migration backup recovery point
    try:
        recovery_id = verify_latest_backup(backup_root, encryption_key, allow_without_backup)
        if recovery_id:
            logger.info("Verified pre-migration backup recovery point: %s", recovery_id)
    except Exception as exc:
        logger.error("Pre-migration backup check failed: %s", exc)
        return 1

    # 2. Acquire PostgreSQL advisory lock so concurrent migrations cannot execute simultaneously
    engine = create_engine(database_url)
    lock_conn = None
    try:
        lock_conn = engine.connect()
        locked = bool(
            lock_conn.execute(
                text("SELECT pg_try_advisory_lock(:lid)"),
                {"lid": MIGRATION_ADVISORY_LOCK_ID},
            ).scalar()
        )
        if not locked:
            logger.error("Another migration holds advisory lock %d; aborting", MIGRATION_ADVISORY_LOCK_ID)
            return 1
        try:
            rev = lock_conn.execute(text("SELECT version_num FROM alembic_version LIMIT 1")).scalar()
        except Exception:
            rev = None
        logger.info("Current database Alembic revision: %s", rev or "<none/fresh>")

        # 3. Run Alembic upgrade head once using the active Python interpreter (never auto-downgrade on failure)
        res = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=False)
        if res.returncode != 0:
            logger.error("alembic upgrade head failed with exit code %d (no automatic downgrade)", res.returncode)
            return res.returncode

        logger.info("Database migrations completed successfully")
        return 0
    except Exception as exc:
        logger.error("Database connectivity or migration lock failed: %s", exc)
        return 1
    finally:
        if lock_conn is not None:
            try:
                lock_conn.execute(
                    text("SELECT pg_advisory_unlock(:lid)"),
                    {"lid": MIGRATION_ADVISORY_LOCK_ID},
                )
            except Exception:
                pass
            lock_conn.close()
        engine.dispose()


if __name__ == "__main__":
    sys.exit(main())
