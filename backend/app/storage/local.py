import os
from pathlib import Path

from app.core.config import PROJECT_ROOT, settings


class LocalStorage:
    def __init__(self):
        storage_path = Path(settings.STORAGE_PATH)
        if not storage_path.is_absolute():
            storage_path = PROJECT_ROOT / storage_path
        self.root = storage_path.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, file_path: Path, storage_key: str) -> str:
        destination = (self.root / storage_key).resolve()
        if not destination.is_relative_to(self.root):
            raise ValueError("Invalid storage key")
        destination.parent.mkdir(parents=True, exist_ok=True)
        os.replace(file_path, destination)
        return storage_key

    def get_path(self, storage_key: str) -> Path:
        path = (self.root / storage_key).resolve()
        if not path.is_relative_to(self.root):
            raise ValueError("Invalid storage key")
        return path

    def delete(self, storage_key: str) -> None:
        path = self.get_path(storage_key)
        if path.exists():
            path.unlink()
