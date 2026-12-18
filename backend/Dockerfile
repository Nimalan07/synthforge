# syntax=docker/dockerfile:1.7

FROM python:3.13-slim AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

COPY backend/requirements.txt /build/backend/requirements.txt
RUN pip install --upgrade pip && \
    pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch && \
    pip install --no-cache-dir -r /build/backend/requirements.txt

COPY ml_engine /build/ml_engine
RUN pip install --no-cache-dir --no-deps /build/ml_engine && \
    pip install --no-cache-dir --upgrade \
    "setuptools>=78.1.1" \
    "wheel>=0.46.2" \
    "jaraco.context>=6.1.0" \
    "urllib3>=2.8.0" \
    "msgpack>=1.2.3"


FROM python:3.13-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    STORAGE_PATH="/app/storage"

WORKDIR /app/backend

RUN apt-get update && apt-get upgrade -y --no-install-recommends && \
    rm -rf /var/lib/apt/lists/* && \
    rm -rf /usr/local/lib/python3.13/site-packages/pip* /usr/local/bin/pip* && \
    groupadd --gid 10005 synthforge-storage && \
    groupadd --gid 10001 appuser && \
    useradd --uid 10001 --gid 10001 --groups synthforge-storage --create-home --shell /usr/sbin/nologin appuser

COPY --from=builder /opt/venv /opt/venv
COPY backend /app/backend

RUN rm -rf /opt/venv/lib/python3.13/site-packages/pip* /opt/venv/bin/pip* && \
    mkdir -p /app/storage/datasets /app/storage/preprocessed /app/storage/synthetic /app/storage/dp_synthetic && \
    chown -R appuser:appuser /app && \
    chown -R appuser:synthforge-storage /app/storage && \
    chmod 2750 /app/storage /app/storage/datasets /app/storage/preprocessed /app/storage/synthetic /app/storage/dp_synthetic

USER appuser

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
