import errno
import os
import shutil
import stat
import tempfile
import time
from pathlib import Path

try:
    import grp
except ImportError:  # pragma: no cover - Windows
    grp = None

from app.core.config import PROJECT_ROOT, settings

SHARED_STORAGE_GROUP = "synthforge-storage"
STORAGE_DIR_MODE = 0o2750
STORAGE_FILE_MODE = 0o640


def _resolve_storage_path(path: Path) -> Path:
    resolved = path.resolve()
    if os.name == "nt":
        raw = str(resolved)
        # Python 3.13 on Windows can return a \\?\ extended-length prefix from realpath()
        # under concurrent directory creation, breaking Path.is_relative_to().
        if raw.startswith("\\\\?\\") and not raw.startswith("\\\\?\\UNC\\"):
            return Path(raw[4:])
    return resolved


def _replace_file(src: Path, dst: Path) -> None:
    if os.name != "nt":
        os.replace(src, dst)
        return
    # Windows MoveFileExW can transiently raise WinError 5 when two threads replace the same path.
    for attempt in range(5):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.01 * (attempt + 1))


def _resolve_shared_storage_gid() -> int | None:
    if grp is None:
        return None
    try:
        return grp.getgrnam(SHARED_STORAGE_GROUP).gr_gid
    except KeyError:
        return None


def _ensure_storage_dir(directory: Path, root: Path, shared_gid: int | None) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        return
    # Ensure root and every created subdirectory carry setgid 2750 and shared GID when configured.
    rel_parts = directory.resolve().relative_to(root).parts
    cur = root
    for part in (None, *rel_parts):
        if part is not None:
            cur = cur / part
        if shared_gid is not None and cur.stat().st_gid != shared_gid:
            os.chown(cur, -1, shared_gid)
        os.chmod(cur, STORAGE_DIR_MODE)


class LocalStorage:
    def __init__(self):
        storage_path = Path(settings.STORAGE_PATH)
        if not storage_path.is_absolute():
            storage_path = PROJECT_ROOT / storage_path
        self.root = _resolve_storage_path(storage_path)
        self._shared_gid = _resolve_shared_storage_gid()
        _ensure_storage_dir(self.root, self.root, self._shared_gid)

    def save(self, file_path: Path, storage_key: str) -> str:
        destination = _resolve_storage_path(self.root / storage_key)
        if not destination.is_relative_to(self.root) or destination == self.root:
            raise ValueError("Invalid storage key")
        _ensure_storage_dir(destination.parent, self.root, self._shared_gid)

        if self._shared_gid is not None:
            if destination.parent.stat().st_gid != self._shared_gid:
                raise PermissionError(
                    f"Storage directory {destination.parent} does not belong to {SHARED_STORAGE_GROUP}"
                )
            os.chown(file_path, -1, self._shared_gid)
        os.chmod(file_path, STORAGE_FILE_MODE)

        try:
            _replace_file(file_path, destination)
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
            fd, tmp_name = tempfile.mkstemp(dir=destination.parent, prefix=".tmp_")
            os.close(fd)
            tmp_path = Path(tmp_name)
            try:
                shutil.copyfile(file_path, tmp_path)
                if self._shared_gid is not None:
                    os.chown(tmp_path, -1, self._shared_gid)
                os.chmod(tmp_path, STORAGE_FILE_MODE)
                os.replace(tmp_path, destination)
                file_path.unlink(missing_ok=True)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
        return storage_key

    def get_path(self, storage_key: str) -> Path:
        path = _resolve_storage_path(self.root / storage_key)
        if not path.is_relative_to(self.root) or path == self.root:
            raise ValueError("Invalid storage key")
        return path

    def delete(self, storage_key: str) -> None:
        path = self.get_path(storage_key)
        if path.exists():
            path.unlink()
