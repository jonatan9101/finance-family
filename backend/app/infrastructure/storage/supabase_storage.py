import re
from typing import Dict, Optional
from urllib.parse import quote
import uuid
import httpx
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    FileStorage,
    FileValidationRule,
    InvalidFileException,
    StorageException,
)


class SupabaseStorageAdapter(FileStorage):
    """Real Supabase Storage REST API adapter for private household-partitioned files."""

    def __init__(
        self,
        supabase_url: str,
        service_role_key: str,
        bucket_name: str = "family-finance-files",
        validation_rule: Optional[FileValidationRule] = None,
        timeout_seconds: float = 30.0,
        client: Optional[httpx.Client] = None,
    ) -> None:
        if not supabase_url or not supabase_url.strip():
            raise ValueError("supabase_url is required for SupabaseStorageAdapter.")
        if not service_role_key or not service_role_key.strip():
            raise ValueError("service_role_key is required for SupabaseStorageAdapter.")

        self.supabase_url = supabase_url.strip().rstrip("/")
        self.service_role_key = service_role_key.strip()
        self.bucket_name = bucket_name.strip() or "family-finance-files"
        self.validation = validation_rule or FileValidationRule()
        self.timeout_seconds = timeout_seconds
        self._client = client

    @property
    def supports_direct_signed_urls(self) -> bool:
        return True

    def _auth_headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        headers = {
            "apikey": self.service_role_key,
            "Authorization": f"Bearer {self.service_role_key}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _request(self, method: str, path: str, **kwargs) -> httpx.Response:
        url = f"{self.supabase_url}{path}"
        if self._client is not None:
            return self._client.request(method, url, **kwargs)
        with httpx.Client(timeout=self.timeout_seconds) as client:
            return client.request(method, url, **kwargs)

    @staticmethod
    def _sanitize_storage_path(storage_path: str) -> str:
        if not storage_path or not isinstance(storage_path, str):
            raise InvalidFileException("storage_path is required.")
        if "\x00" in storage_path:
            raise InvalidFileException("Path traversal attempt detected.")
        clean_path = storage_path.replace("\\", "/").lstrip("/")
        segments = [seg for seg in clean_path.split("/") if seg]
        if not segments or any(seg in (".", "..") for seg in segments):
            raise InvalidFileException("Path traversal attempt detected.")
        return "/".join(segments)

    @staticmethod
    def _encode_path(clean_path: str) -> str:
        return "/".join(quote(seg, safe="") for seg in clean_path.split("/"))

    @staticmethod
    def _is_not_found_response(response: httpx.Response) -> bool:
        if response.status_code == 404:
            return True
        if response.status_code == 400:
            body_lower = response.text.lower()
            return "not_found" in body_lower or "not found" in body_lower
        return False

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
        if "/" in household_id or "\\" in household_id or ".." in household_id:
            raise InvalidFileException("Invalid household_id for storage path.")
        if not filename or not isinstance(filename, str):
            raise InvalidFileException("filename is required.")
        if not content:
            raise InvalidFileException("File content cannot be empty.")
        if len(content) > self.validation.max_size_bytes:
            raise InvalidFileException(
                f"File size ({len(content)} bytes) exceeds maximum allowed ({self.validation.max_size_bytes} bytes)."
            )
        normalized_mime = mime_type.lower().strip()
        if normalized_mime not in self.validation.allowed_mime_types:
            raise InvalidFileException(
                f"MIME type '{mime_type}' is not allowed. Allowed: {sorted(self.validation.allowed_mime_types)}"
            )

        safe_filename = re.sub(r"[^a-zA-Z0-9_.-]", "_", filename)
        file_id = str(uuid.uuid4())[:8]
        stored_name = f"{file_id}_{safe_filename}"

        if subfolder:
            safe_subfolder = re.sub(r"[^a-zA-Z0-9_-]", "_", subfolder)
            rel_path = f"{household_id}/{safe_subfolder}/{stored_name}"
        else:
            rel_path = f"{household_id}/{stored_name}"

        encoded_bucket = quote(self.bucket_name, safe="")
        encoded_path = self._encode_path(rel_path)

        try:
            response = self._request(
                "POST",
                f"/storage/v1/object/{encoded_bucket}/{encoded_path}",
                headers=self._auth_headers(
                    {
                        "Content-Type": normalized_mime,
                        "x-upsert": "true",
                    }
                ),
                content=content,
            )
        except httpx.HTTPError as exc:
            raise StorageException(f"Failed to upload file to Supabase Storage: {exc.__class__.__name__}") from exc

        if response.status_code not in (200, 201):
            raise StorageException(
                f"Supabase Storage upload failed with HTTP {response.status_code}."
            )

        return rel_path

    def get_file(self, storage_path: str) -> bytes:
        clean_path = self._sanitize_storage_path(storage_path)
        encoded_bucket = quote(self.bucket_name, safe="")
        encoded_path = self._encode_path(clean_path)

        try:
            response = self._request(
                "GET",
                f"/storage/v1/object/{encoded_bucket}/{encoded_path}",
                headers=self._auth_headers(),
            )
        except httpx.HTTPError as exc:
            raise StorageException(f"Failed to download file from Supabase Storage: {exc.__class__.__name__}") from exc

        if self._is_not_found_response(response):
            raise FileNotFoundStorageException(f"File not found: {storage_path}")
        if response.status_code != 200:
            raise StorageException(
                f"Supabase Storage download failed with HTTP {response.status_code}."
            )

        return response.content

    def get_signed_url(self, storage_path: str, expires_in_seconds: int = 300) -> str:
        clean_path = self._sanitize_storage_path(storage_path)
        if expires_in_seconds <= 0:
            raise InvalidFileException("expires_in_seconds must be greater than 0.")

        encoded_bucket = quote(self.bucket_name, safe="")
        encoded_path = self._encode_path(clean_path)

        try:
            response = self._request(
                "POST",
                f"/storage/v1/object/sign/{encoded_bucket}/{encoded_path}",
                headers=self._auth_headers({"Content-Type": "application/json"}),
                json={"expiresIn": int(expires_in_seconds)},
            )
        except httpx.HTTPError as exc:
            raise StorageException(f"Failed to generate signed URL from Supabase Storage: {exc.__class__.__name__}") from exc

        if self._is_not_found_response(response):
            raise FileNotFoundStorageException(f"File not found: {storage_path}")
        if response.status_code != 200:
            raise StorageException(
                f"Supabase Storage sign URL failed with HTTP {response.status_code}."
            )

        payload = response.json()
        signed_part = payload.get("signedURL") or payload.get("signedUrl")
        if not signed_part or not isinstance(signed_part, str):
            raise StorageException("Supabase Storage did not return a signedURL.")

        if signed_part.startswith(("http://", "https://")):
            return signed_part
        if signed_part.startswith("/storage/v1/"):
            return f"{self.supabase_url}{signed_part}"
        if not signed_part.startswith("/"):
            signed_part = f"/{signed_part}"
        return f"{self.supabase_url}/storage/v1{signed_part}"

    def delete_file(self, storage_path: str) -> bool:
        clean_path = self._sanitize_storage_path(storage_path)
        encoded_bucket = quote(self.bucket_name, safe="")
        encoded_path = self._encode_path(clean_path)

        try:
            response = self._request(
                "DELETE",
                f"/storage/v1/object/{encoded_bucket}/{encoded_path}",
                headers=self._auth_headers(),
            )
        except httpx.HTTPError as exc:
            raise StorageException(f"Failed to delete file from Supabase Storage: {exc.__class__.__name__}") from exc

        if self._is_not_found_response(response):
            return False
        if response.status_code in (200, 204):
            return True

        raise StorageException(
            f"Supabase Storage delete failed with HTTP {response.status_code}."
        )
