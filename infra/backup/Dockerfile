FROM alpine:3.23

RUN apk upgrade --no-cache \
    && apk add --no-cache postgresql17-client python3 py3-cryptography \
    && addgroup -g 10002 -S backup \
    && addgroup -g 10005 -S synthforge-storage \
    && adduser -u 10002 -S -G backup backup \
    && addgroup backup synthforge-storage \
    && mkdir -p /backups /app/storage /mlflow/artifacts \
    && chown -R backup:backup /backups \
    && chgrp synthforge-storage /app/storage \
    && chmod 2750 /app/storage

COPY infra/backup/backup_manager.py /usr/local/bin/backup_manager.py
COPY infra/backup/entrypoint.sh /usr/local/bin/backup-entrypoint.sh
RUN chmod 755 /usr/local/bin/backup_manager.py /usr/local/bin/backup-entrypoint.sh

USER backup

ENTRYPOINT ["/usr/local/bin/backup-entrypoint.sh"]
