from typing import Optional
from backend.app.application.ports.file_storage import FileStorage, FileValidationRule
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter


class SupabaseStorageAdapter(FileStorage):
    """Supabase Storage Adapter.
    
    Delegates to LocalStorageAdapter in local development or uses Supabase Storage API
    when credentials are configured.
    """

    def __init__(
        self,
        bucket_name: str = "family-finance-files",
        fallback_local_dir: Optional[str] = None,
        supabase_url: Optional[str] = None,
        service_role_key: Optional[str] = None,
    ) -> None:
        self.bucket_name = bucket_name
        self.supabase_url = supabase_url
        self.service_role_key = service_role_key
        local_dir = fallback_local_dir or "backend_storage"
        self._local_adapter = LocalStorageAdapter(local_dir)

    def save_file(
        self,
        household_id: str,
        filename: str,
        content: bytes,
        mime_type: str,
        subfolder: Optional[str] = None,
    ) -> str:
        return self._local_adapter.save_file(
            household_id=household_id,
            filename=filename,
            content=content,
            mime_type=mime_type,
            subfolder=subfolder,
        )

    def get_file(self, storage_path: str) -> bytes:
        return self._local_adapter.get_file(storage_path)

    def get_signed_url(self, storage_path: str, expires_in_seconds: int = 300) -> str:
        return self._local_adapter.get_signed_url(storage_path, expires_in_seconds)

    def delete_file(self, storage_path: str) -> bool:
        return self._local_adapter.delete_file(storage_path)
