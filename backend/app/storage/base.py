from contextlib import AbstractContextManager
from pathlib import Path, PurePosixPath
import re
from typing import Protocol, runtime_checkable

ALLOWED_STORAGE_PREFIXES: tuple[str, ...] = (
    "datasets/",
    "preprocessed/",
    "synthetic/",
    "dp_synthetic/",
)

_SAFE_KEY_RE = re.compile(r"^[A-Za-z0-9._/-]+$")


def validate_storage_key(storage_key: str) -> str:
    """Validate and normalize an artifact storage key against traversal and unsafe prefixes."""
    if not isinstance(storage_key, str) or not storage_key:
        raise ValueError("Invalid storage key")
    if "\x00" in storage_key or "\\" in storage_key or storage_key.startswith("/"):
        raise ValueError("Invalid storage key")
    if "//" in storage_key:
        raise ValueError("Invalid storage key")
    if not _SAFE_KEY_RE.fullmatch(storage_key):
        raise ValueError("Invalid storage key")

    parts = PurePosixPath(storage_key).parts
    if not parts or any(part in {"", ".", ".."} for part in parts):
        raise ValueError("Invalid storage key")

    if not any(storage_key.startswith(prefix) for prefix in ALLOWED_STORAGE_PREFIXES):
        raise ValueError("Invalid storage key prefix")

    return storage_key


@runtime_checkable
class StorageBackend(Protocol):
    """Common storage interface for local filesystem and remote object storage backends."""

    def save(self, file_path: Path, storage_key: str) -> str:
        ...

    def delete(self, storage_key: str) -> None:
        ...

    def read_bytes(self, storage_key: str) -> bytes:
        ...

    def exists(self, storage_key: str) -> bool:
        ...

    def open_local_path(self, storage_key: str) -> AbstractContextManager[Path]:
        ...
