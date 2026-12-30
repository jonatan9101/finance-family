import os
from pathlib import Path
import re
from typing import Optional
import uuid
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    FileStorage,
    FileValidationRule,
    InvalidFileException,
    StorageException,
)


class LocalStorageAdapter(FileStorage):
    """Local filesystem storage adapter partitioned strictly by household_id."""

    def __init__(
        self,
        base_dir: str,
        validation_rule: Optional[FileValidationRule] = None,
    ) -> None:
        self.base_dir = Path(base_dir).resolve()
        self.validation = validation_rule or FileValidationRule()
        self.base_dir.mkdir(parents=True, exist_ok=True)

    @property
    def supports_direct_signed_urls(self) -> bool:
        return False

    def _resolve_safe_path(
        self,
        storage_path: str,
        *,
        expected_household_id: Optional[str] = None,
    ) -> Path:
        if not storage_path or not isinstance(storage_path, str):
            raise InvalidFileException("storage_path is required.")
        if "\x00" in storage_path:
            raise InvalidFileException("Path traversal attempt detected.")

        normalized = storage_path.replace("\\", "/")
        if normalized.startswith("/") or re.match(r"^[a-zA-Z]:", normalized):
            raise InvalidFileException("Path traversal attempt detected.")

        raw_segments = normalized.split("/")
        if any(seg in ("", ".", "..") for seg in raw_segments) or len(raw_segments) < 2:
            raise InvalidFileException("Path traversal attempt detected.")

        if expected_household_id is not None:
            if not expected_household_id or "/" in expected_household_id or "\\" in expected_household_id or ".." in expected_household_id:
                raise InvalidFileException("Invalid household_id for storage path.")
            if raw_segments[0] != expected_household_id:
                raise InvalidFileException("Storage path does not belong to the requested household.")

        full_path = (self.base_dir / Path(*raw_segments)).resolve()
        if not full_path.is_relative_to(self.base_dir):
            raise InvalidFileException("Path traversal attempt detected.")

        if expected_household_id is not None:
            household_root = (self.base_dir / expected_household_id).resolve()
            if not full_path.is_relative_to(household_root):
                raise InvalidFileException("Storage path does not belong to the requested household.")

        return full_path

    def save_file(
        self,
        household_id: str,
        filename: str,
        content: bytes,
        mime_type: str,
        subfolder: Optional[str] = None,
    ) -> str:
        if not household_id or not isinstance(household_id, str):
            raise InvalidFileException("household_id is required.")
        if "/" in household_id or "\\" in household_id or ".." in household_id or "\x00" in household_id:
            raise InvalidFileException("Invalid household_id for storage path.")
        if not filename or not isinstance(filename, str):
            raise InvalidFileException("filename is required.")
        if not content:
            raise InvalidFileException("File content cannot be empty.")
        if len(content) > self.validation.max_size_bytes:
            raise InvalidFileException(
                f"File size ({len(content)} bytes) exceeds maximum allowed ({self.validation.max_size_bytes} bytes)."
            )
        if mime_type.lower() not in self.validation.allowed_mime_types:
            raise InvalidFileException(
                f"MIME type '{mime_type}' is not allowed. Allowed: {sorted(self.validation.allowed_mime_types)}"
            )

        # Sanitize filename
        safe_filename = re.sub(r"[^a-zA-Z0-9_.-]", "_", filename)
        if safe_filename in ("", ".", ".."):
            safe_filename = "file"
        file_id = str(uuid.uuid4())[:8]
        stored_name = f"{file_id}_{safe_filename}"

        if subfolder:
            safe_subfolder = re.sub(r"[^a-zA-Z0-9_-]", "_", subfolder)
            rel_path = f"{household_id}/{safe_subfolder}/{stored_name}"
        else:
            rel_path = f"{household_id}/{stored_name}"

        full_path = self._resolve_safe_path(rel_path, expected_household_id=household_id)
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)

        return rel_path.replace("\\", "/")

    def get_file(self, storage_path: str, *, household_id: Optional[str] = None) -> bytes:
        full_path = self._resolve_safe_path(storage_path, expected_household_id=household_id)

        if not full_path.is_file():
            raise FileNotFoundStorageException(f"File not found: {storage_path}")

        try:
            return full_path.read_bytes()
        except FileNotFoundError as exc:
            raise FileNotFoundStorageException(f"File not found: {storage_path}") from exc
        except OSError as exc:
            raise StorageException(
                f"Failed to read local evidence file ({exc.__class__.__name__})."
            ) from exc

    def get_signed_url(self, storage_path: str, expires_in_seconds: int = 300) -> str:
        # Local storage does not expose direct public/signed URLs; callers should check
        # supports_direct_signed_urls and route through the authenticated API endpoint.
        self._resolve_safe_path(storage_path)
        if expires_in_seconds <= 0:
            raise InvalidFileException("expires_in_seconds must be greater than 0.")
        raise InvalidFileException(
            "LocalStorageAdapter does not support direct signed URLs; use the authenticated evidence endpoint."
        )

    def delete_file(self, storage_path: str, *, household_id: Optional[str] = None) -> bool:
        try:
            full_path = self._resolve_safe_path(storage_path, expected_household_id=household_id)
        except InvalidFileException:
            return False

        if full_path.is_file():
            full_path.unlink()
            return True
        return False
