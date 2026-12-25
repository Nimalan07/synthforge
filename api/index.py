from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
ML_ENGINE_SRC_DIR = REPO_ROOT / "ml_engine" / "src"

for path_entry in (str(BACKEND_DIR), str(ML_ENGINE_SRC_DIR)):
    if path_entry not in sys.path:
        sys.path.insert(0, path_entry)

from app.main import app as _fastapi_app  # noqa: E402

class _TrailingSlashNormalizer:
    """Prevent Vercel edge (strip slash) <-> FastAPI (add slash) redirect loops."""

    def __init__(self, asgi_app):
        self._app = asgi_app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            path = scope.get("path", "")
            if path in {"/api/v1/organizations", "/api/v1/users"} or (
                path.startswith("/api/v1/organizations/") and path.endswith("/projects")
            ):
                scope = dict(scope)
                scope["path"] = f"{path}/"
                raw_path = scope.get("raw_path")
                if isinstance(raw_path, bytes) and not raw_path.endswith(b"/"):
                    scope["raw_path"] = raw_path + b"/"
        await self._app(scope, receive, send)


app = _TrailingSlashNormalizer(_fastapi_app)
