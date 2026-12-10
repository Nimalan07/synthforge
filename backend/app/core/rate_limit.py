import hashlib
import logging
import unicodedata

from fastapi import HTTPException, Request, status
import redis

from app.core.config import settings
from app.core.redis_client import get_redis_client

logger = logging.getLogger(__name__)

# Atomic fixed-window counter with guaranteed TTL on first increment.
_FIXED_WINDOW_LUA = """
local current = redis.call("INCR", KEYS[1])
if current == 1 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
end
local ttl = redis.call("TTL", KEYS[1])
if ttl < 0 then
    redis.call("EXPIRE", KEYS[1], tonumber(ARGV[1]))
    ttl = tonumber(ARGV[1])
end
return {current, ttl}
"""


def _hash_identifier(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def normalize_email_identifier(email: str) -> str:
    """Normalize email consistently and return a SHA-256 hex digest (no raw PII in Redis)."""
    normalized = unicodedata.normalize("NFKC", email).strip().lower()
    return _hash_identifier(normalized)


def extract_client_ip(request: Request) -> str:
    """Extract direct client IP without trusting unverified X-Forwarded-For headers."""
    if request.client and request.client.host:
        return request.client.host.strip()
    return "unknown"


def _consume_limit(
    client: redis.Redis,
    key: str,
    max_attempts: int,
    window_seconds: int,
) -> tuple[bool, int]:
    result = client.eval(_FIXED_WINDOW_LUA, 1, key, str(window_seconds))
    count = int(result[0])
    ttl = max(1, int(result[1]))
    return count <= max_attempts, ttl


def _enforce_buckets(buckets: list[tuple[str, int, int]]) -> None:
    if not settings.AUTH_RATE_LIMIT_ENABLED:
        return

    try:
        client = get_redis_client()
        retry_after = 0
        exceeded = False
        for key, max_attempts, window_seconds in buckets:
            allowed, ttl = _consume_limit(client, key, max_attempts, window_seconds)
            if not allowed:
                exceeded = True
                retry_after = max(retry_after, ttl)
    except redis.RedisError:
        # Fail closed when distributed rate-limit storage is unavailable.
        logger.warning("Authentication rate limiter unavailable due to Redis error")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication service temporarily unavailable",
        )

    if exceeded:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many authentication attempts. Please try again later.",
            headers={"Retry-After": str(max(1, retry_after))},
        )


def enforce_login_rate_limit(request: Request, email: str) -> None:
    """Apply distributed IP and hashed-account rate limits to login attempts."""
    ip_hash = _hash_identifier(extract_client_ip(request))
    acct_hash = normalize_email_identifier(email)
    _enforce_buckets(
        [
            (
                f"rl:login:ip:{ip_hash}",
                settings.AUTH_LOGIN_IP_MAX_ATTEMPTS,
                settings.AUTH_LOGIN_IP_WINDOW_SECONDS,
            ),
            (
                f"rl:login:acct:{acct_hash}",
                settings.AUTH_LOGIN_ACCOUNT_MAX_ATTEMPTS,
                settings.AUTH_LOGIN_ACCOUNT_WINDOW_SECONDS,
            ),
        ]
    )


def enforce_register_rate_limit(request: Request) -> None:
    """Apply distributed IP rate limiting to account registration."""
    ip_hash = _hash_identifier(extract_client_ip(request))
    _enforce_buckets(
        [
            (
                f"rl:register:ip:{ip_hash}",
                settings.AUTH_REGISTER_IP_MAX_ATTEMPTS,
                settings.AUTH_REGISTER_IP_WINDOW_SECONDS,
            ),
        ]
    )
