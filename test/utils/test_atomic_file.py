from pathlib import Path
from typing import Never

import pytest
from pytest_mock import MockerFixture

from sonartk.util.atomic_file import AtomicFileStore, FileTooLargeError
from sonartk.util.save_store import SaveStore


def test_round_trip_and_size_limit(tmp_path: Path) -> None:
    store = AtomicFileStore(tmp_path / "data" / "state.bin")
    assert not store.exists()
    store.write(b"hello")
    assert store.exists()
    assert store.read(5) == b"hello"
    with pytest.raises(FileTooLargeError):
        store.read(4)
    with pytest.raises(ValueError):
        store.read(-1)


def test_failed_replacement_preserves_old_file(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    store = AtomicFileStore(tmp_path / "state.bin")
    store.write(b"old")
    mocker.patch(
        "sonartk.util.atomic_file.os.replace", side_effect=OSError("denied")
    )
    with pytest.raises(OSError, match="denied"):
        store.write(b"new")
    assert store.read(3) == b"old"
    assert list(tmp_path.iterdir()) == [store.path]


def test_save_store_uses_caller_codec_and_enforces_size(
    tmp_path: Path,
) -> None:
    store = SaveStore(
        tmp_path / "save.bin",
        encode=lambda value: value.encode(),
        decode=lambda data: data.decode(),
        max_bytes=5,
    )
    store.save("hello")
    assert store.load() == "hello"
    with pytest.raises(ValueError, match="size limit"):
        store.save("too long")
    assert store.load() == "hello"


def test_save_store_rejects_negative_limit_and_checks_existence(
    tmp_path: Path,
) -> None:
    path = tmp_path / "save.bin"
    with pytest.raises(ValueError, match="negative"):
        SaveStore(path, encode=bytes, decode=bytes, max_bytes=-1)
    store = SaveStore(path, encode=bytes, decode=bytes, max_bytes=0)
    assert not store.exists()
    store.save(b"")
    assert store.exists()
    assert store.load() == b""


def test_failed_temporary_file_creation_preserves_original(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    store = AtomicFileStore(tmp_path / "state.bin")
    store.write(b"old")
    mocker.patch(
        "sonartk.util.atomic_file.tempfile.NamedTemporaryFile",
        side_effect=OSError("cannot create temporary file"),
    )
    with pytest.raises(OSError, match="cannot create"):
        store.write(b"new")
    assert store.read(3) == b"old"


def test_failed_flush_preserves_original_and_cleans_temporary(
    tmp_path: Path, mocker: MockerFixture
) -> None:
    store = AtomicFileStore(tmp_path / "state.bin")
    store.write(b"old")
    mocker.patch("sonartk.util.atomic_file.os.fsync", side_effect=OSError)
    with pytest.raises(OSError):
        store.write(b"new")
    assert store.read(3) == b"old"
    assert list(tmp_path.iterdir()) == [store.path]


def test_save_store_propagates_codec_errors_without_overwriting(
    tmp_path: Path,
) -> None:
    path = tmp_path / "save.bin"
    path.write_bytes(b"old")

    def fail(value: object) -> Never:
        raise ValueError("invalid snapshot")

    store: SaveStore[str] = SaveStore(
        path, encode=fail, decode=fail, max_bytes=8
    )
    with pytest.raises(ValueError, match="invalid snapshot"):
        store.save("new")
    assert path.read_bytes() == b"old"
    with pytest.raises(ValueError, match="invalid snapshot"):
        store.load()
