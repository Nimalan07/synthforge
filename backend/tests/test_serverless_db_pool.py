from sqlalchemy import NullPool, QueuePool, create_engine, event, text
from sqlalchemy.orm import sessionmaker

from app.core import database as db_module
from app.core.config import Settings, settings


def test_standard_mode_retains_queue_pool(monkeypatch):
    monkeypatch.setattr(settings, "DB_USE_NULL_POOL", False)
    monkeypatch.setattr(settings, "DEMO_MODE", False)

    pg_engine = db_module.build_engine(
        "postgresql+psycopg://user:secret@db.example.com:5432/synthforge"
    )
    try:
        assert isinstance(pg_engine.pool, QueuePool)
        assert pg_engine.pool.size() == settings.DB_POOL_SIZE
        assert pg_engine.pool._max_overflow == settings.DB_MAX_OVERFLOW
        assert pg_engine.pool._timeout == settings.DB_POOL_TIMEOUT
    finally:
        pg_engine.dispose()


def test_explicit_null_pool_uses_null_pool_and_disables_prepared_statements(monkeypatch):
    monkeypatch.setattr(settings, "DB_USE_NULL_POOL", True)
    monkeypatch.setattr(settings, "DEMO_MODE", False)

    pg_engine = db_module.build_engine(
        "postgresql+psycopg://user:secret@ep-demo-pooler.us-east-1.aws.neon.tech:5432/synthforge"
    )
    try:
        assert isinstance(pg_engine.pool, NullPool)
        _, cparams = pg_engine.dialect.create_connect_args(pg_engine.url)
        assert cparams.get("prepare_threshold") is None
    finally:
        pg_engine.dispose()


def test_demo_mode_automatically_enables_null_pool(monkeypatch):
    monkeypatch.setattr(settings, "DB_USE_NULL_POOL", False)
    monkeypatch.setattr(settings, "DEMO_MODE", True)

    pg_engine = db_module.build_engine(
        "postgresql+psycopg://user:secret@ep-demo-pooler.us-east-1.aws.neon.tech:5432/synthforge"
    )
    try:
        assert isinstance(pg_engine.pool, NullPool)
    finally:
        pg_engine.dispose()


def test_null_pool_closes_connection_on_session_close(tmp_path):
    db_file = tmp_path / "nullpool_close.db"
    test_engine = create_engine(f"sqlite:///{db_file.as_posix()}", poolclass=NullPool)
    closed_count = 0

    @event.listens_for(test_engine, "close")
    def _on_close(_dbapi_conn, _conn_record):
        nonlocal closed_count
        closed_count += 1

    try:
        TestSession = sessionmaker(bind=test_engine, autoflush=False, autocommit=False)
        session = TestSession()
        assert session.execute(text("SELECT 1")).scalar_one() == 1
        assert closed_count == 0
        session.close()
        assert closed_count == 1
    finally:
        test_engine.dispose()


def test_db_use_null_pool_setting_defaults_false_and_preserves_prod_validation():
    default_settings = Settings(_env_file=None)
    assert default_settings.DB_USE_NULL_POOL is False

    prod_settings = Settings(
        _env_file=None,
        APP_ENV="production",
        DB_USE_NULL_POOL=True,
        JWT_SECRET_KEY="A" * 32,
        DATABASE_URL="postgresql+psycopg://u:StrongProdPw!@db.example.com:5432/synthforge",
        REDIS_URL="rediss://:StrongRedisPw!@redis.example.com:6379/0",
        CELERY_BROKER_URL="rediss://:StrongRedisPw!@redis.example.com:6379/0",
        CELERY_RESULT_BACKEND="rediss://:StrongRedisPw!@redis.example.com:6379/1",
        MLFLOW_TRACKING_URI="https://mlflow.example.com",
        MLFLOW_BACKEND_STORE_URI="postgresql+psycopg://u:StrongMlfPw!@db.example.com:5432/mlflow",
        MLFLOW_TRACKING_USERNAME="mlflow_prod",
        MLFLOW_TRACKING_PASSWORD="StrongMlfUserPw!",
        ALLOWED_HOSTS=["api.example.com"],
        ALLOWED_ORIGINS=["https://app.example.com"],
        TRUSTED_PROXY_CIDRS=["10.0.0.0/8"],
        METRICS_AUTH_TOKEN="metrics_prod_token_12345",
    )
    assert prod_settings.DB_USE_NULL_POOL is True
