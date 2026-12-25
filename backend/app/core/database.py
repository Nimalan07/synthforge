from sqlalchemy import NullPool, create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings


def build_engine(
    database_url: str | None = None,
    *,
    use_null_pool: bool | None = None,
):
    """Create a SQLAlchemy engine, using NullPool for serverless demo mode when enabled."""
    url = (database_url or settings.DATABASE_URL).strip()
    is_sqlite = url.lower().startswith("sqlite")
    if is_sqlite:
        return create_engine(
            url,
            pool_pre_ping=settings.DB_POOL_PRE_PING,
        )

    null_pool = (
        (settings.DB_USE_NULL_POOL or settings.DEMO_MODE)
        if use_null_pool is None
        else use_null_pool
    )
    if null_pool:
        kwargs: dict = {"poolclass": NullPool}
        if url.lower().startswith("postgresql+psycopg://"):
            # Disable psycopg3 automatic prepared statements for PgBouncer/Neon transaction pooling.
            kwargs["connect_args"] = {"prepare_threshold": None}
        return create_engine(url, **kwargs)

    return create_engine(
        url,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        pool_pre_ping=settings.DB_POOL_PRE_PING,
    )


engine = build_engine()

SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
