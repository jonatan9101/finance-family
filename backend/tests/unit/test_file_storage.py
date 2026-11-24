import tempfile
import pytest
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    FileValidationRule,
    InvalidFileException,
)
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter


@pytest.fixture
def temp_storage_dir():
    with tempfile.TemporaryDirectory() as tmpdir:
        yield tmpdir


def test_save_and_retrieve_file(temp_storage_dir: str) -> None:
    storage = LocalStorageAdapter(base_dir=temp_storage_dir)
    content = b"Contenido de prueba de WhatsApp"
    path = storage.save_file(
        household_id="hh-1",
        filename="_chat.txt",
        content=content,
        mime_type="text/plain",
        subfolder="chats",
    )

    assert path.startswith("hh-1/chats/")
    assert "_chat.txt" in path

    retrieved = storage.get_file(path)
    assert retrieved == content


def test_reject_unsupported_mime_type(temp_storage_dir: str) -> None:
    storage = LocalStorageAdapter(base_dir=temp_storage_dir)
    with pytest.raises(InvalidFileException, match="MIME type 'application/x-executable' is not allowed"):
        storage.save_file(
            household_id="hh-1",
            filename="malicious.exe",
            content=b"MZ12345",
            mime_type="application/x-executable",
        )


def test_reject_oversized_file(temp_storage_dir: str) -> None:
    rule = FileValidationRule(max_size_bytes=100)
    storage = LocalStorageAdapter(base_dir=temp_storage_dir, validation_rule=rule)
    oversized = b"A" * 150

    with pytest.raises(InvalidFileException, match="exceeds maximum allowed"):
        storage.save_file(
            household_id="hh-1",
            filename="big.txt",
            content=oversized,
            mime_type="text/plain",
        )


def test_file_not_found(temp_storage_dir: str) -> None:
    storage = LocalStorageAdapter(base_dir=temp_storage_dir)
    with pytest.raises(FileNotFoundStorageException):
        storage.get_file("hh-1/non_existent.txt")


def test_prevent_directory_traversal(temp_storage_dir: str) -> None:
    storage = LocalStorageAdapter(base_dir=temp_storage_dir)
    with pytest.raises(InvalidFileException, match="traversal"):
        storage.get_file("../../etc/passwd")


def test_delete_file(temp_storage_dir: str) -> None:
    storage = LocalStorageAdapter(base_dir=temp_storage_dir)
    path = storage.save_file("hh-1", "receipt.png", b"image data", "image/png")
    assert storage.delete_file(path) is True
    assert storage.delete_file(path) is False
