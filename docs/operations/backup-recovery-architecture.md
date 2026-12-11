# SYNTHFORGE Backup & Recovery Architecture (Phase 4.4-A)

## 1. Persistent Data Inventory

| # | Asset | Storage Location / Volume | Persistence Mechanism | Currently Backed Up | Recovery Dependencies | Consistency Requirement |
|---|---|---|---|---|---|---|
| 1 | **Application PostgreSQL (`synthforge_db`)** | `postgres_data` (`/var/lib/postgresql/data`) | PostgreSQL 17 relational DB (`alembic` head `5f1cd9f53b58`) | Yes (via `infra/backup` Phase 4.4-B) | `synthforge` role & grants | Must stay consistent with `storage_data` artifact keys (`datasets.storage_key`, `dataset_versions.storage_key`, `preprocessing_runs.output_storage_key`, `synthesis_runs.artifact_key`, `dp_synthesis_runs.artifact_key`, `evaluation_runs.report_key`) |
| 2 | **MLflow PostgreSQL (`mlflow_db`)** | `postgres_data` (`/var/lib/postgresql/data`) | PostgreSQL 17 relational DB (`mlflow db upgrade` + `basic-auth` tables) | Yes (via `infra/backup` Phase 4.4-B) | `mlflow` role & `MLFLOW_FLASK_SERVER_SECRET_KEY` | Must stay consistent with `mlflow_data` (`/mlflow/artifacts`) |
| 3 | **Uploaded Datasets & Versions** | `storage_data` (`/app/storage`) | Local filesystem (`LocalStorage` atomic `os.replace`) | Yes (via `infra/backup` Phase 4.4-C) | `datasets` & `dataset_versions` rows in `synthforge_db` | DB row `storage_key` must resolve to an existing file |
| 4 | **Preprocessing Outputs** | `storage_data` (`/app/storage`) | Local filesystem | Yes (via `infra/backup` Phase 4.4-C) | `preprocessing_runs.output_storage_key` in `synthforge_db` | DB row `output_storage_key` must resolve to an existing file |
| 5 | **Synthetic & DP-VAE Artifacts** | `storage_data` (`/app/storage`) | Local filesystem | Yes (via `infra/backup` Phase 4.4-C) | `synthesis_runs.artifact_key`, `dp_synthesis_runs.artifact_key` in `synthforge_db` | Critical for DP budget auditability (`dp_synthesis_runs`) |
| 6 | **Evaluation Reports** | `storage_data` (`/app/storage`) | Local filesystem | Yes (via `infra/backup` Phase 4.4-C) | `evaluation_runs.report_key` in `synthforge_db` | Linked to `evaluation_runs` |
| 7 | **MLflow Artifacts** | `mlflow_data` (`/mlflow/artifacts`) | Local filesystem (`--serve-artifacts`) | Yes (via `infra/backup` Phase 4.4-C) | `mlflow_db` run `artifact_uri` | Must match `mlflow_db` run metadata |
| 8 | **Redis (`redis_data`)** | `redis_data` (`/data`) | Redis 7 AOF (`--appendonly yes`) | **Rebuildable** (intentionally excluded from point-in-time archive) | Ephemeral rate-limit counters (`rl:*`), revoked JWT `jti` TTL keys, Celery broker | Durable job state lives in `background_jobs` (`synthforge_db`); stale/lost Celery jobs are recovered by `maintenance_tasks.recover_stale_state` |
| 9 | **Prometheus (`prometheus_data`)** | `prometheus_data` (`/prometheus`) | Prometheus TSDB | **Intentionally excluded** (disposable operational telemetry) | Scrape config tracked in Git (`infra/prometheus/prometheus.yml`) | Historical time-series metrics are non-authoritative operational telemetry |
| 10 | **Grafana (`grafana_data`)** | `grafana_data` (`/var/lib/grafana`) | Grafana SQLite + provisioning | **Rebuildable** (Git-tracked provisioning) / **Requires separate backup** if ad-hoc UI dashboards are created | Provisioning & dashboards in `infra/grafana/provisioning/` and `infra/grafana/dashboards/` | Export any ad-hoc user-managed dashboards to JSON in Git or back up `grafana_data` separately |
| 11 | **Backup Archive (`backup_data`)** | `backup_data` (`/backups`) | Encrypted backup bundles (`SFBK01` AES-256-GCM + PBKDF2-HMAC-SHA256) | **Requires separate off-site replication** | `BACKUP_ENCRYPTION_KEY` (stored outside `backup_data`) | Replicate off-host / to S3-compatible object storage for full host-loss DR |

## 2. Backup Boundaries & Consistency Strategy

Because `synthforge_db` holds `storage_key`, `output_storage_key`, `artifact_key`, and `report_key` references to `/app/storage` (and `mlflow_db` holds `artifact_uri` references to `/mlflow/artifacts`), backing up PostgreSQL and filesystem artifacts independently can create broken references.

**Coordinated Backup Boundary & Consistency Guarantees:**
1. Acquire an exclusive backup lock (`.backup.lock`) so no overlapping backup runs execute concurrently.
2. Snapshot **PostgreSQL first** (`pg_dump --format=custom` for `synthforge_db` and `mlflow_db`, plus `pg_dumpall --roles-only` for cluster roles) using `pg_dump`'s repeatable-read transaction snapshot.
3. Immediately copy persistent **filesystem artifacts** (`storage_data` and `mlflow_data`, excluding `*.tmp`, `*.part`, `*.pyc`, `__pycache__`, and escaping symlinks) into an isolated staging snapshot (`_snapshot/`), checking `(st_size, st_mtime_ns)` before and after copy to detect concurrent modifications.
4. Compute SHA-256 checksums on the immutable `_snapshot/` files, and **fail closed** if any committed DB row references a missing artifact key (`missing_referenced_keys` must be empty).
5. Archive `_snapshot/`, encrypt with **AES-256-GCM** using a per-file 16-byte salt, **PBKDF2-HMAC-SHA256 (600,000 iterations)** key derivation, and a fresh 96-bit CSPRNG nonce (`SFBK01` header), verify `pg_restore --list` and all SHA-256 checksums, and atomically promote from `.staging/` to `backups/YYYY/MM/DD/<backup-id>/`.

## 3. Recommended Backup Schedule & Retention

- **Schedule:** Automated daily backups via the `backup` scheduler service (`BACKUP_INTERVAL_SECONDS=86400` default) plus mandatory pre-migration backup verification before `alembic upgrade head`.
- **Retention Defaults (configurable):**
  - Daily backups: **7 days**
  - Weekly backups: **4 weeks**
  - Monthly backups: **6 months**
- **Safety Guards:** Retention only prunes backups with `status == "completed"` that pass integrity validation, **never** deletes the latest successful backup, and **never** deletes a backup locked by an active restore.

## 4. Known Limitations

- **Local filesystem copy vs. POSIX LVM/ZFS snapshot:** When `storage_data` is a standard Docker volume, copying files while a worker is writing a new artifact relies on `LocalStorage`'s atomic `os.replace` pattern (files appear atomically at their final key) plus post-copy manifest verification of DB-referenced keys. For zero-window high-write-rate production clusters, underlying block/filesystem snapshots or versioned object storage (S3) should be used.
- **Off-site replication:** Local backup volumes protect against accidental DB drops, failed migrations, and container corruption, but not full host/disk loss unless synced off-site (e.g., via the S3-compatible destination adapter or encrypted off-host replication).
