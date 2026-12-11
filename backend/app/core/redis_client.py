import redis

from app.core.config import settings


def get_redis_client(
    url: str | None = None,
    socket_timeout: float = 2.0,
) -> redis.Redis:
    """Return a short-timeout Redis client backed by the configured authenticated URL."""
    return redis.Redis.from_url(
        url or settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=socket_timeout,
        socket_timeout=socket_timeout,
    )
