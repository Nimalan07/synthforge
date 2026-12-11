#!/bin/sh
set -eu

if [ -z "${MLFLOW_BACKEND_STORE_URI:-}" ]; then
  echo "ERROR: MLFLOW_BACKEND_STORE_URI is required in production" >&2
  exit 1
fi

case "${MLFLOW_BACKEND_STORE_URI}" in
  postgresql://*|postgresql+psycopg://*|postgresql+psycopg2://*)
    ;;
  *)
    echo "ERROR: MLFLOW_BACKEND_STORE_URI must use PostgreSQL in production" >&2
    exit 1
    ;;
esac

if [ -z "${MLFLOW_AUTH_ADMIN_USERNAME:-}" ] || [ -z "${MLFLOW_AUTH_ADMIN_PASSWORD:-}" ]; then
  echo "ERROR: MLFLOW_AUTH_ADMIN_USERNAME and MLFLOW_AUTH_ADMIN_PASSWORD are required" >&2
  exit 1
fi

if [ -z "${MLFLOW_FLASK_SERVER_SECRET_KEY:-}" ]; then
  echo "ERROR: MLFLOW_FLASK_SERVER_SECRET_KEY is required" >&2
  exit 1
fi

AUTH_DB_URI="${MLFLOW_AUTH_DATABASE_URI:-${MLFLOW_BACKEND_STORE_URI}}"
AUTH_CONFIG_PATH="/tmp/basic_auth.ini"

umask 077
cat > "${AUTH_CONFIG_PATH}" <<EOF
[mlflow]
default_permission = NO_PERMISSIONS
database_uri = ${AUTH_DB_URI}
authorization_function = mlflow.server.auth:authenticate_request_basic_auth
grant_default_workspace_access = false
EOF
chmod 600 "${AUTH_CONFIG_PATH}"

export MLFLOW_AUTH_CONFIG_PATH="${AUTH_CONFIG_PATH}"

mlflow db upgrade "${MLFLOW_BACKEND_STORE_URI}"

exec mlflow server \
  --host 0.0.0.0 \
  --port 5000 \
  --allowed-hosts "${MLFLOW_ALLOWED_HOSTS:-mlflow,mlflow:5000,localhost,localhost:5000,127.0.0.1,127.0.0.1:5000}" \
  --app-name basic-auth \
  --backend-store-uri "${MLFLOW_BACKEND_STORE_URI}" \
  --default-artifact-root "${MLFLOW_DEFAULT_ARTIFACT_ROOT:-/mlflow/artifacts}" \
  --serve-artifacts
