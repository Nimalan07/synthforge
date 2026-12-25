from contextlib import AbstractContextManager, contextmanager, nullcontext
import logging
from pathlib import Path
from typing import Any, Iterator

from fastapi import HTTPException
from fastapi.responses import FileResponse, Response

from app.core.config import settings
from app.storage.base import StorageBackend, validate_storage_key
from app.storage.local import LocalStorage
from app.storage.supabase import SupabaseStorage

logger = logging.getLogger(__name__)


class LocalStorageAdapter:
    """Wraps LocalStorage to satisfy the StorageBackend protocol without altering LocalStorage."""

    def __init__(self, inner: LocalStorage | None = None) -> None:
        self._inner = inner or LocalStorage()

    def save(self, file_path: Path, storage_key: str) -> str:
        safe_key = validate_storage_key(storage_key)
        return self._inner.save(file_path, safe_key)

    def delete(self, storage_key: str) -> None:
        safe_key = validate_storage_key(storage_key)
        self._inner.delete(safe_key)

    def read_bytes(self, storage_key: str) -> bytes:
        safe_key = validate_storage_key(storage_key)
        path = self._inner.get_path(safe_key)
        if not path.is_file():
            raise FileNotFoundError(f"Object not found: {safe_key}")
        return path.read_bytes()

    def exists(self, storage_key: str) -> bool:
        safe_key = validate_storage_key(storage_key)
        return self._inner.get_path(safe_key).is_file()

    @contextmanager
    def open_local_path(self, storage_key: str) -> Iterator[Path]:
        safe_key = validate_storage_key(storage_key)
        yield self._inner.get_path(safe_key)

    def get_path(self, storage_key: str) -> Path:
        return self._inner.get_path(storage_key)


def get_storage_backend() -> StorageBackend:
    """Select the configured storage backend (LocalStorage by default)."""
    backend = settings.STORAGE_BACKEND.strip().lower()
    if backend == "supabase":
        return SupabaseStorage()
    if backend == "local":
        return LocalStorageAdapter()
    raise ValueError(f"Unsupported STORAGE_BACKEND: {settings.STORAGE_BACKEND}")


class ConfiguredStorageProxy:
    """Delegates storage operations dynamically to get_storage_backend()."""

    def save(self, file_path: Path, storage_key: str) -> str:
        return get_storage_backend().save(file_path, storage_key)

    def delete(self, storage_key: str) -> None:
        get_storage_backend().delete(storage_key)

    def read_bytes(self, storage_key: str) -> bytes:
        return get_storage_backend().read_bytes(storage_key)

    def exists(self, storage_key: str) -> bool:
        return get_storage_backend().exists(storage_key)

    def open_local_path(self, storage_key: str) -> AbstractContextManager[Path]:
        return get_storage_backend().open_local_path(storage_key)

    def get_path(self, storage_key: str) -> Path:
        backend = get_storage_backend()
        if hasattr(backend, "get_path"):
            return backend.get_path(storage_key)
        raise RuntimeError(
            "Direct get_path() is unavailable on remote storage; use open_local_path()"
        )


def storage_exists(storage_obj: Any, storage_key: str) -> bool:
    """Check whether an artifact exists on either a StorageBackend or raw LocalStorage."""
    if hasattr(storage_obj, "exists"):
        return bool(storage_obj.exists(storage_key))
    return bool(storage_obj.get_path(storage_key).is_file())


def open_storage_path(
    storage_obj: Any,
    storage_key: str,
) -> AbstractContextManager[Path]:
    """Yield a readable local Path for an artifact, cleaning up any temporary copy on exit."""
    if hasattr(storage_obj, "open_local_path"):
        return storage_obj.open_local_path(storage_key)
    return nullcontext(storage_obj.get_path(storage_key))


def safe_delete_storage(
    storage_obj: Any,
    storage_key: str,
    *,
    context: str = "",
) -> None:
    """Best-effort compensating delete after DB rollback; logs safe metadata on failure."""
    try:
        storage_obj.delete(storage_key)
    except Exception:
        logger.warning(
            "Compensating storage delete failed after rollback",
            extra={"storage_key": storage_key, "context": context},
        )


def build_artifact_download_response(
    storage_obj: Any,
    storage_key: str,
    filename: str,
    not_found_detail: str,
) -> Response:
    """Return a FileResponse for local storage or streamed bytes Response for remote storage."""
    backend = (
        get_storage_backend()
        if isinstance(storage_obj, ConfiguredStorageProxy)
        else storage_obj
    )
    if isinstance(backend, (LocalStorage, LocalStorageAdapter)) or hasattr(
        backend, "get_path"
    ):
        path = backend.get_path(storage_key)
        if not path.is_file():
            raise HTTPException(status_code=404, detail=not_found_detail)
        return FileResponse(
            path=path,
            filename=filename,
            media_type="application/octet-stream",
        )

    try:
        data = backend.read_bytes(storage_key)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=not_found_detail) from exc

    return Response(
        content=data,
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
