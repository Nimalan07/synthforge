#!/bin/sh
set -eu

MLFLOW_USER="${MLFLOW_DB_USER:-mlflow}"
MLFLOW_DB="${MLFLOW_DB_NAME:-mlflow_db}"
MLFLOW_PASS="${MLFLOW_DB_PASSWORD:-}"

if [ -n "${MLFLOW_PASS}" ]; then
  OWNER_USER="${MLFLOW_USER}"
  psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" \
    -v mlflow_user="${MLFLOW_USER}" \
    -v mlflow_pass="${MLFLOW_PASS}" <<'EOSQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'mlflow_user', :'mlflow_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'mlflow_user')
\gexec
EOSQL
else
  OWNER_USER="${POSTGRES_USER}"
fi

psql -v ON_ERROR_STOP=1 --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" \
  -v owner_user="${OWNER_USER}" \
  -v mlflow_db="${MLFLOW_DB}" <<'EOSQL'
SELECT format('CREATE DATABASE %I OWNER %I', :'mlflow_db', :'owner_user')
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = :'mlflow_db')
\gexec
EOSQL
