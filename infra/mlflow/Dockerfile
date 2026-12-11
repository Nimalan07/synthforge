FROM ghcr.io/mlflow/mlflow:v3.18.0

RUN pip install --no-cache-dir "mlflow[auth]==3.18.0" "psycopg2-binary>=2.9.9,<3.0" \
    && groupadd --gid 10001 mlflow \
    && useradd --uid 10001 --gid 10001 --create-home --shell /bin/sh mlflow \
    && mkdir -p /mlflow/artifacts \
    && chown -R mlflow:mlflow /mlflow

COPY infra/mlflow/entrypoint.sh /usr/local/bin/mlflow-entrypoint.sh
RUN chmod 755 /usr/local/bin/mlflow-entrypoint.sh

USER mlflow

EXPOSE 5000

ENTRYPOINT ["/usr/local/bin/mlflow-entrypoint.sh"]
