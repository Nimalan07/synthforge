from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.config import settings

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_AUTH_COOKIE_NAME = "synthforge_access_token"
_CSRF_HEADER_NAME = "x-requested-with"
_CSRF_HEADER_VALUE = "XMLHttpRequest"
_CSRF_EXEMPT_PATHS = frozenset({"/api/v1/auth/login", "/api/v1/auth/register"})


class CSRFMiddleware(BaseHTTPMiddleware):
    """Enforce custom-header and Origin/Referer checks on cookie-authenticated mutations."""

    async def dispatch(self, request: Request, call_next):
        if request.method.upper() not in _UNSAFE_METHODS:
            return await call_next(request)

        if request.url.path in _CSRF_EXEMPT_PATHS:
            return await call_next(request)

        # Match authentication precedence: Bearer credentials bypass cookie CSRF checks.
        auth_header = request.headers.get("authorization") or ""
        if auth_header.lower().startswith("bearer ") and auth_header[7:].strip():
            return await call_next(request)

        if not request.cookies.get(_AUTH_COOKIE_NAME):
            return await call_next(request)

        header_val = (request.headers.get(_CSRF_HEADER_NAME) or "").strip()
        if header_val != _CSRF_HEADER_VALUE:
            return JSONResponse(
                status_code=403,
                content={
                    "detail": "CSRF validation failed: missing or invalid X-Requested-With header"
                },
            )

        allowed_origins = set(settings.normalized_allowed_origins)

        origin = request.headers.get("origin")
        if origin is not None:
            if origin.strip().rstrip("/") not in allowed_origins:
                return JSONResponse(
                    status_code=403,
                    content={"detail": "CSRF validation failed: untrusted origin"},
                )
        else:
            referer = request.headers.get("referer")
            if referer is not None:
                parsed = urlsplit(referer.strip())
                ref_origin = (
                    f"{parsed.scheme}://{parsed.netloc}".rstrip("/")
                    if parsed.scheme and parsed.netloc
                    else ""
                )
                if not ref_origin or ref_origin not in allowed_origins:
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "CSRF validation failed: untrusted referer"},
                    )

        return await call_next(request)
