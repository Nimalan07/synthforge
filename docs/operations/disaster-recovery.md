# SYNTHFORGE Disaster Recovery Runbook (Phase 4.4-E)

## 1. Identifying the Latest Valid Backup

Backups are stored under `backups/YYYY/MM/DD/<backup-id>/` with an atomic status summary at `backups/.status.json`.

```bash
# Check latest backup status (contains no secrets)
cat /backups/.status.json

# List completed manifests chronologically
find /backups -name manifest.json | sort
```

## 2. Verifying Backup Integrity

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backup \
  python3 /usr/local/bin/backup_manager.py verify-pre-migration
```

To dry-run verification of a specific backup ID:

```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backup \
  python3 /usr/local/bin/backup_manager.py restore \
    --backup-id <BACKUP_ID> \
    --target-env staging \
    --dry-run
```

## 3. Staging Restore (Mandatory Fire Drill Before Production)

1. Create isolated staging databases (`synthforge_staging`, `mlflow_staging`) and staging artifact directories.
2. Run `backup_manager.py restore` targeting staging:

```bash
python3 /usr/local/bin/backup_manager.py \
  --app-db synthforge_staging \
  --mlflow-db mlflow_staging \
  --storage-path /tmp/staging_storage \
  --mlflow-artifacts-path /tmp/staging_mlflow \
  restore --backup-id <BACKUP_ID> --target-env staging
```

3. Verify Alembic revision (`alembic current`), table counts, dataset downloads, synthetic/DP artifact integrity, and MLflow experiment/run queries.

## 4. Production Recovery Procedure

1. **Stop mutating traffic & workers:**
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml stop nginx api frontend worker-cpu worker-isolated worker-eval worker-maintenance celery-beat mlflow
   ```
2. **Verify target backup** (`--dry-run`).
3. **Execute destructive restore** (requires explicit `--confirm-destructive`):
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.prod.yml run --rm backup \
     python3 /usr/local/bin/backup_manager.py restore \
       --backup-id <BACKUP_ID> \
       --target-env production \
       --confirm-destructive
   ```
4. **Verify database & artifact state:** Confirm `alembic current`, `mlflow_db` connectivity, and artifact checksums passed (built into `restore`).
5. **Restart services in dependency order:** `postgres`, `redis`, `migrate`, `mlflow`, `api`, workers, `celery-beat`, `frontend`, `nginx`.
6. **Smoke test:** Verify `/api/v1/health`, login, dataset download, DP budget view, and `/api/v1/mlops/experiments`.

## 5. Handling Failed Restores

- `restore` verifies all SHA-256 checksums, decrypts into an isolated `0700` temp directory, verifies every extracted artifact's SHA-256 checksum **before** touching target storage, and runs `pg_restore --single-transaction` so a mid-restore SQL error rolls back the database cleanly.
- If a migration (`alembic upgrade head`) fails, `migrate.py` exits non-zero (blocking `api` and worker startup) and **never** runs `alembic downgrade` automatically. To recover, restore the verified pre-migration backup ID logged by `migrate.py` using the staging-then-production procedure above.
- **Recommended staged cutover:** Always restore into isolated `*_staging` databases and staging directories first, run application smoke tests, and only then execute production restore during a maintenance window.

## 6. Rotating Backup Encryption Keys

1. Generate a new strong passphrase/key (>= 12 chars, recommended 32+ random chars) for `BACKUP_ENCRYPTION_KEY` and increment `BACKUP_KEY_VERSION` (e.g. `v2`).
2. Keep previous keys indexed by `encryption_key_version` in a secure offline secret vault until all historical backups encrypted with them age out of retention.
3. Update `BACKUP_ENCRYPTION_KEY` and `BACKUP_KEY_VERSION` in the production environment, run an immediate `backup_manager.py backup`, and verify `verify-pre-migration` succeeds with the new key.

## 7. Recovering When the Backup Host Is Unavailable

- Configure off-site encrypted replication (e.g., S3-compatible bucket or encrypted remote volume sync) so backups do not reside solely on the database host.
- On a replacement host, provision PostgreSQL 17, mount the off-site backup archive and `BACKUP_ENCRYPTION_KEY`, and run the staging/production restore procedure above.
