import redis

from app.core.config import settings


def get_redis_client() -> redis.Redis:
    """Return a short-timeout Redis client backed by settings.REDIS_URL."""
    return redis.Redis.from_url(
        settings.REDIS_URL,
        decode_responses=True,
        socket_connect_timeout=2,
        socket_timeout=2,
    )
