from threading import Lock

import redis

from app.core.config import settings

_CLIENT_CACHE: dict[tuple[str, float, float], redis.Redis] = {}
_CACHE_LOCK = Lock()


def get_redis_client(
    url: str | None = None,
    socket_timeout: float | None = None,
    socket_connect_timeout: float | None = None,
) -> redis.Redis:
    """Return a short-timeout Redis client backed by the configured authenticated URL."""
    resolved_url = url or settings.REDIS_URL
    read_timeout = (
        settings.REDIS_SOCKET_TIMEOUT if socket_timeout is None else float(socket_timeout)
    )
    if socket_connect_timeout is not None:
        connect_timeout = float(socket_connect_timeout)
    elif socket_timeout is not None:
        connect_timeout = float(socket_timeout)
    else:
        connect_timeout = settings.REDIS_SOCKET_CONNECT_TIMEOUT

    cache_key = (resolved_url, connect_timeout, read_timeout)
    with _CACHE_LOCK:
        client = _CLIENT_CACHE.get(cache_key)
        if client is None:
            client = redis.Redis.from_url(
                resolved_url,
                decode_responses=True,
                socket_connect_timeout=connect_timeout,
                socket_timeout=read_timeout,
            )
            _CLIENT_CACHE[cache_key] = client
        return client


def clear_redis_client_cache() -> None:
    """Close and clear cached Redis clients."""
    with _CACHE_LOCK:
        clients = list(_CLIENT_CACHE.values())
        _CLIENT_CACHE.clear()
    for client in clients:
        try:
            client.close()
        except Exception:
            pass
