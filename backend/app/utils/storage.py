"""Asset storage abstraction — local filesystem now, object storage later."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import BinaryIO, Optional, Tuple

from app.core.config import get_settings

SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


class StorageBackend:
    def save(
        self,
        project_id: str,
        data: bytes,
        *,
        filename: str,
        subdir: str = "refs",
    ) -> str:
        raise NotImplementedError

    def delete(self, relative_path: str) -> None:
        raise NotImplementedError

    def absolute_path(self, relative_path: str) -> Path:
        raise NotImplementedError

    def read(self, relative_path: str) -> bytes:
        raise NotImplementedError


class LocalStorage(StorageBackend):
    def __init__(self, root: Optional[str] = None):
        settings = get_settings()
        self.root = Path(root or settings.storage_root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_name(self, filename: str) -> str:
        base = Path(filename or "file").name
        base = SAFE_NAME.sub("_", base).strip("._") or "file"
        return base[:180]

    def save(
        self,
        project_id: str,
        data: bytes,
        *,
        filename: str,
        subdir: str = "refs",
    ) -> str:
        safe = self._safe_name(filename)
        unique = f"{uuid.uuid4().hex[:12]}_{safe}"
        rel = Path("projects") / project_id / subdir / unique
        abs_path = self.root / rel
        abs_path.parent.mkdir(parents=True, exist_ok=True)
        abs_path.write_bytes(data)
        return str(rel).replace("\\", "/")

    def delete(self, relative_path: str) -> None:
        path = self.absolute_path(relative_path)
        if path.exists() and path.is_file():
            path.unlink()

    def absolute_path(self, relative_path: str) -> Path:
        # Prevent path traversal
        candidate = (self.root / relative_path).resolve()
        if not str(candidate).startswith(str(self.root)):
            raise ValueError("Invalid storage path")
        return candidate

    def read(self, relative_path: str) -> bytes:
        return self.absolute_path(relative_path).read_bytes()


_storage: Optional[StorageBackend] = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        _storage = LocalStorage()
    return _storage


def set_storage(backend: Optional[StorageBackend]) -> None:
    """Test hook."""
    global _storage
    _storage = backend
