"""Local filesystem storage adapter."""

from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from .base import (
    InvalidStoragePath,
    StorageAdapter,
    StorageEntry,
    normalize_storage_path,
    resolve_within,
)


class LocalStorageAdapter(StorageAdapter):
    """Store files on the local filesystem."""

    provider = "local"

    def __init__(self, root: Optional[Path] = None):
        if root is None:
            root = Path.home() / ".gis_mcp" / "data"
        self._root = Path(root).expanduser().resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def get_local_root(self) -> Path:
        return self._root

    def _resolve(self, path: str = "") -> Path:
        return resolve_within(self._root, path)

    def write_bytes(self, path: str, data: bytes) -> str:
        clean = normalize_storage_path(path)
        target = self._resolve(clean)
        if target == self._root:
            raise InvalidStoragePath("A file path inside the storage folder is required")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return clean

    def read_bytes(self, path: str) -> bytes:
        target = self._resolve(path)
        if not target.is_file():
            raise FileNotFoundError(f"File not found: {path}")
        return target.read_bytes()

    def exists(self, path: str = "") -> bool:
        return self._resolve(path).exists()

    def is_file(self, path: str) -> bool:
        return self._resolve(path).is_file()

    def is_dir(self, path: str = "") -> bool:
        return self._resolve(path).is_dir()

    def ensure_dir(self, path: str) -> None:
        self._resolve(path).mkdir(parents=True, exist_ok=True)

    def list_dir(self, path: str = "") -> List[StorageEntry]:
        target = self._resolve(path)
        if not target.exists():
            raise FileNotFoundError(f"Path not found: {path or 'root'}")

        if target.is_file():
            stat = target.stat()
            clean = normalize_storage_path(path)
            return [
                StorageEntry(
                    name=target.name,
                    path=clean,
                    type="file",
                    size=stat.st_size,
                    modified=stat.st_mtime,
                )
            ]

        entries: List[StorageEntry] = []
        for item in target.iterdir():
            try:
                if not item.resolve().is_relative_to(self._root):
                    continue
            except (OSError, RuntimeError):
                continue
            stat = item.stat()
            relative = item.relative_to(self._root)
            entries.append(
                StorageEntry(
                    name=item.name,
                    path=str(relative).replace("\\", "/"),
                    type="file" if item.is_file() else "directory",
                    size=stat.st_size if item.is_file() else None,
                    modified=stat.st_mtime,
                )
            )
        entries.sort(key=lambda e: (e.type != "directory", e.name.lower()))
        return entries

    def describe(self) -> str:
        return f"local:{self._root}"
