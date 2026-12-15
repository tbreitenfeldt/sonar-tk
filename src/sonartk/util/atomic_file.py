"""Bounded reads and atomic replacement for a single file."""

import os
import tempfile
from pathlib import Path


class FileTooLargeError(ValueError):
    """A file exceeded the caller's read limit."""


class AtomicFileStore:
    def __init__(self, path: Path) -> None:
        self.path = path

    def exists(self) -> bool:
        try:
            self.path.stat()
        except FileNotFoundError:
            return False
        return True

    def read(self, max_bytes: int) -> bytes:
        if max_bytes < 0:
            raise ValueError("The size limit must not be negative.")
        with self.path.open("rb") as file:
            data = file.read(max_bytes + 1)
        if len(data) > max_bytes:
            raise FileTooLargeError(f"File exceeds {max_bytes} bytes.")
        return data

    def write(self, data: bytes) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                dir=self.path.parent, prefix=".save-", delete=False
            ) as file:
                temporary = Path(file.name)
                file.write(data)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary, self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
