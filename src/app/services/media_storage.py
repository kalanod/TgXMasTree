from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile
from typing import BinaryIO, Protocol


class MediaMissing(FileNotFoundError):
    pass


class MediaStorage(Protocol):
    def put(self, key: str, source: Path, content_type: str) -> None: ...
    def size(self, key: str) -> int: ...
    def open(self, key: str, byte_range: tuple[int, int] | None = None) -> tuple[BinaryIO, int]: ...
    def items(self) -> Iterator[tuple[str, datetime]]: ...
    def delete(self, key: str) -> None: ...
    def check(self) -> None: ...


class FileMediaStorage:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)

    def put(self, key: str, source: Path, content_type: str) -> None:
        target = self.root / key
        target.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=target.parent, delete=False) as pending:
            path = Path(pending.name)
            try:
                with source.open("rb") as data:
                    copyfileobj(data, pending)
                pending.close()
                path.replace(target)
            finally:
                pending.close()
                path.unlink(missing_ok=True)

    def size(self, key: str) -> int:
        try:
            return (self.root / key).stat().st_size
        except FileNotFoundError:
            raise MediaMissing(key) from None

    def open(self, key: str, byte_range: tuple[int, int] | None = None) -> tuple[BinaryIO, int]:
        path = self.root / key
        size = self.size(key)
        body = path.open("rb")
        if byte_range is not None:
            start, end = byte_range
            body.seek(start)
            size = end - start + 1
        return body, size

    def items(self) -> Iterator[tuple[str, datetime]]:
        for path in (self.root / "tree").glob("*/*"):
            if path.is_file():
                yield path.relative_to(self.root).as_posix(), datetime.fromtimestamp(path.stat().st_mtime, UTC)

    def delete(self, key: str) -> None:
        path = self.root / key
        path.unlink(missing_ok=True)
        try:
            path.parent.rmdir()
        except OSError:
            pass

    def check(self) -> None:
        if not self.root.is_dir():
            raise OSError("Media directory unavailable")
