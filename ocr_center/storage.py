"""Blob storage for original files and derived artifacts.

Only a local-filesystem backend exists today. Anything S3-compatible can be added
by implementing the same methods; the service never touches paths directly
except through `local_path`, which an S3 backend would satisfy by downloading to
a temp file.
"""

import shutil
from pathlib import Path
from typing import Protocol


class Storage(Protocol):
    def put_file(self, key: str, src: Path) -> None: ...
    def local_path(self, key: str) -> Path: ...
    def exists(self, key: str) -> bool: ...
    def delete_prefix(self, prefix: str) -> None: ...
    def delete_if_empty(self, prefix: str) -> None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if not p.is_relative_to(self.root):
            raise ValueError("invalid storage key")
        return p

    def put_file(self, key: str, src: Path) -> None:
        dst = self._path(key)
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(dst.suffix + ".part")
        shutil.copyfile(src, tmp)
        tmp.replace(dst)  # atomic on the same filesystem

    def local_path(self, key: str) -> Path:
        return self._path(key)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def delete_prefix(self, prefix: str) -> None:
        p = self._path(prefix)
        if p.is_dir():
            shutil.rmtree(p)
        elif p.exists():
            p.unlink()

    def delete_if_empty(self, prefix: str) -> None:
        p = self._path(prefix)
        if p.is_dir() and not any(p.iterdir()):
            p.rmdir()
