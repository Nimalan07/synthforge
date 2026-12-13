FROM alpine:3.23

RUN apk upgrade --no-cache \
    && apk add --no-cache postgresql17-client python3 py3-cryptography \
    && addgroup -g 10002 -S backup \
    && adduser -u 10002 -S -G backup backup \
    && mkdir -p /backups /app/storage /mlflow/artifacts \
    && chown -R backup:backup /backups

COPY infra/backup/backup_manager.py /usr/local/bin/backup_manager.py
COPY infra/backup/entrypoint.sh /usr/local/bin/backup-entrypoint.sh
RUN chmod 755 /usr/local/bin/backup_manager.py /usr/local/bin/backup-entrypoint.sh

USER backup

ENTRYPOINT ["/usr/local/bin/backup-entrypoint.sh"]
