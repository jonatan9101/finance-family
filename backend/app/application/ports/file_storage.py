from dataclasses import dataclass
from typing import Optional, Protocol, Set


@dataclass(frozen=True)
class FileValidationRule:
    max_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    allowed_mime_types: Set[str] = frozenset({
        "text/plain",
        "image/jpeg",
        "image/jpg",
        "image/png",
        "image/webp",
        "application/pdf",
    })


class StorageException(Exception):
    """Base exception for file storage operations."""
    pass


class InvalidFileException(StorageException):
    """Raised when file exceeds size or has disallowed MIME type."""
    pass


class FileNotFoundStorageException(StorageException):
    """Raised when the requested file does not exist in storage."""
    pass


class FileStorage(Protocol):
    """Port for secure, private file storage partitioned by household."""

    @property
    def supports_direct_signed_urls(self) -> bool:
        """True when get_signed_url() returns an externally reachable signed URL (e.g. Supabase Storage)."""
        ...

    def save_file(
        self,
        household_id: str,
        filename: str,
        content: bytes,
        mime_type: str,
        subfolder: Optional[str] = None,
    ) -> str:
        """Saves file content privately and returns relative storage path."""
        ...

    def get_file(self, storage_path: str) -> bytes:
        """Retrieves raw file content bytes."""
        ...

    def get_signed_url(self, storage_path: str, expires_in_seconds: int = 300) -> str:
        """Generates a short-lived signed URL for safe temporary client access."""
        ...

    def delete_file(self, storage_path: str) -> bool:
        """Deletes file from storage."""
        ...
