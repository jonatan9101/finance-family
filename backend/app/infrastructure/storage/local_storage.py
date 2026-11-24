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
        file_id = str(uuid.uuid4())[:8]
        stored_name = f"{file_id}_{safe_filename}"

        if subfolder:
            safe_subfolder = re.sub(r"[^a-zA-Z0-9_-]", "_", subfolder)
            rel_path = f"{household_id}/{safe_subfolder}/{stored_name}"
        else:
            rel_path = f"{household_id}/{stored_name}"

        full_path = self.base_dir / rel_path
        full_path.parent.mkdir(parents=True, exist_ok=True)
        full_path.write_bytes(content)

        return rel_path.replace("\\", "/")

    def get_file(self, storage_path: str) -> bytes:
        clean_path = storage_path.replace("\\", "/").lstrip("/")
        full_path = (self.base_dir / clean_path).resolve()

        # Prevent directory traversal attacks
        if not str(full_path).startswith(str(self.base_dir)):
            raise InvalidFileException("Path traversal attempt detected.")

        if not full_path.is_file():
            raise FileNotFoundStorageException(f"File not found: {storage_path}")

        return full_path.read_bytes()

    def get_signed_url(self, storage_path: str, expires_in_seconds: int = 300) -> str:
        # Mock local signed URL
        clean_path = storage_path.replace("\\", "/").lstrip("/")
        return f"/api/files/download/{clean_path}?token=signed_{expires_in_seconds}"

    def delete_file(self, storage_path: str) -> bool:
        clean_path = storage_path.replace("\\", "/").lstrip("/")
        full_path = (self.base_dir / clean_path).resolve()

        if str(full_path).startswith(str(self.base_dir)) and full_path.is_file():
            full_path.unlink()
            return True
        return False
