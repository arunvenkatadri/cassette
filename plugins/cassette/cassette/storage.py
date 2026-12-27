"""Where artifacts live.

Cassette does not manage storage. Everything that reads inputs or persists
outputs goes through the small :class:`ArtifactStore` interface so the local
filesystem can later be swapped for LaminDB (``ln.Artifact(...).save()``),
object storage or anything else, without touching validation, comparison,
splitting or export logic.
"""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class ArtifactStore(Protocol):
    """Minimal storage interface.

    ``local_path`` materialises an artifact for reading and returns a local
    path; ``save`` persists a finished local file under ``key`` and returns the
    URI it can be found at later.
    """

    def local_path(self, uri: str | Path) -> Path: ...

    def save(self, local_file: Path, key: str | Path) -> str: ...


class LocalStore:
    """Plain filesystem storage. ``key`` is a path, relative to ``root`` if given."""

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root) if root is not None else None

    def _resolve(self, key: str | Path) -> Path:
        path = Path(key)
        if self.root is not None and not path.is_absolute():
            path = self.root / path
        return path

    def exists(self, key: str | Path) -> bool:
        return self._resolve(key).exists()

    def local_path(self, uri: str | Path) -> Path:
        path = self._resolve(str(uri).removeprefix("file://"))
        if not path.exists():
            raise FileNotFoundError(path)
        return path

    def save(self, local_file: Path, key: str | Path) -> str:
        dest = self._resolve(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if Path(local_file).resolve() != dest.resolve():
            shutil.move(str(local_file), dest)
        return str(dest.resolve())


def sha256sum(path: str | Path, chunk_size: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as fh:
        while chunk := fh.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()
