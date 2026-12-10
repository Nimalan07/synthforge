import logging

from fastapi import HTTPException, status
import redis

from app.core.redis_client import get_redis_client

logger = logging.getLogger(__name__)

_REVOKED_PREFIX = "jwt:revoked:"


def _revocation_key(jti: str) -> str:
    return f"{_REVOKED_PREFIX}{jti}"


def revoke_token_jti(jti: str, ttl_seconds: int) -> None:
    """Persist a revoked JWT jti in Redis until its natural expiration."""
    try:
        client = get_redis_client()
        client.set(_revocation_key(jti), "1", ex=max(1, int(ttl_seconds)))
    except redis.RedisError:
        logger.warning("Token revocation failed due to Redis error")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        )


def is_token_jti_revoked(jti: str) -> bool:
    """Check whether a JWT jti is revoked; fail closed if Redis is unavailable."""
    try:
        client = get_redis_client()
        return bool(client.exists(_revocation_key(jti)))
    except redis.RedisError:
        logger.warning("Token revocation check failed due to Redis error")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        )
