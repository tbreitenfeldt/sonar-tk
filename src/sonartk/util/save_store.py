"""A single-slot save store using caller-owned serialization and validation."""

from pathlib import Path
from typing import Callable, Generic, TypeVar

from sonartk.util.atomic_file import AtomicFileStore, FileTooLargeError

T = TypeVar("T")


class SaveStore(Generic[T]):
    """Persist snapshots without prescribing their schema or encryption."""

    def __init__(
        self,
        path: Path,
        *,
        encode: Callable[[T], bytes],
        decode: Callable[[bytes], T],
        max_bytes: int,
    ) -> None:
        if max_bytes < 0:
            raise ValueError("The size limit must not be negative.")
        self.file = AtomicFileStore(path)
        self.encode = encode
        self.decode = decode
        self.max_bytes = max_bytes

    def exists(self) -> bool:
        return self.file.exists()

    def save(self, snapshot: T) -> None:
        data = self.encode(snapshot)
        if len(data) > self.max_bytes:
            raise FileTooLargeError("Encoded save exceeds the size limit.")
        self.file.write(data)

    def load(self) -> T:
        return self.decode(self.file.read(self.max_bytes))
