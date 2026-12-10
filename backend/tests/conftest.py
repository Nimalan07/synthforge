import pytest
import redis

from app.core.redis_client import get_redis_client


@pytest.fixture(autouse=True)
def _reset_auth_rate_limit_keys_per_test():
    """Clear testclient rate-limit keys between tests so unrelated tests don't collide on IP."""
    def _cleanup() -> None:
        try:
            client = get_redis_client()
            for pattern in ("rl:login:*", "rl:register:*"):
                keys = list(client.scan_iter(match=pattern, count=200))
                if keys:
                    client.delete(*keys)
        except redis.RedisError:
            pass

    _cleanup()
    yield
    _cleanup()
