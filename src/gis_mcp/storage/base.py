"""Abstract storage adapter interface."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")


class InvalidStoragePath(ValueError):
    """Raised when a storage path is invalid or leaves the storage root."""


def normalize_storage_path(path: Optional[str]) -> str:
    """
    Return ``path`` as a clean, ``/``-separated path relative to the storage root.

    Leading slashes are ignored. Parent-directory segments, drive-qualified
    paths, and NUL bytes are rejected.
    """
    raw = str(path or "")
    if "\x00" in raw:
        raise InvalidStoragePath("Invalid storage path")

    parts: List[str] = []
    for part in raw.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == ".." or (not parts and _DRIVE_PREFIX.match(part)):
            raise InvalidStoragePath(f"Invalid storage path: {raw}")
        parts.append(part)
    return "/".join(parts)


def resolve_within(root: Path, path: Optional[str]) -> Path:
    """Resolve ``path`` under ``root`` and reject anything that escapes it."""
    clean = normalize_storage_path(path)
    if not clean:
        return root
    try:
        target = (root / clean).resolve()
    except (OSError, RuntimeError, ValueError) as exc:
        raise InvalidStoragePath(f"Invalid storage path: {clean}") from exc
    if not target.is_relative_to(root):
        raise InvalidStoragePath(f"Storage path is outside the storage folder: {clean}")
    return target


@dataclass
class StorageEntry:
    """Metadata for a file or directory in storage."""

    name: str
    path: str
    type: str  # "file" or "directory"
    size: Optional[int] = None
    modified: Optional[float] = None


class StorageAdapter(ABC):
    """Interface for reading and writing files in a storage backend."""

    provider: str = "base"

    @abstractmethod
    def write_bytes(self, path: str, data: bytes) -> str:
        """Write bytes to ``path`` (relative to storage root). Returns the stored path."""

    @abstractmethod
    def read_bytes(self, path: str) -> bytes:
        """Read bytes from ``path``."""

    @abstractmethod
    def exists(self, path: str = "") -> bool:
        """Return True if the path exists."""

    @abstractmethod
    def is_file(self, path: str) -> bool:
        """Return True if the path is a file."""

    @abstractmethod
    def is_dir(self, path: str = "") -> bool:
        """Return True if the path is a directory (or storage root)."""

    @abstractmethod
    def list_dir(self, path: str = "") -> List[StorageEntry]:
        """List immediate children of a directory."""

    @abstractmethod
    def ensure_dir(self, path: str) -> None:
        """Create a directory (and parents) if needed."""

    @abstractmethod
    def get_local_root(self) -> Path:
        """
        Return a local filesystem root for GIS libraries that need real paths.

        Cloud adapters may use a local cache directory and sync as needed.
        """

    def resolve_local_path(self, file_path: str, relative_to_storage: bool = True) -> Path:
        """
        Resolve ``file_path`` to a local Path.

        Absolute paths are returned as-is. Relative paths are joined to the
        local storage root when ``relative_to_storage`` is True.
        """
        path = Path(file_path)
        if path.is_absolute():
            return path.expanduser().resolve()
        if relative_to_storage:
            return (self.get_local_root() / path).resolve()
        return path.expanduser().resolve()

    def describe(self) -> str:
        """Human-readable description of this storage backend."""
        return f"{self.provider}:{self.get_local_root()}"
