from dataclasses import dataclass
import os
from typing import Tuple
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    FileStorage,
    InvalidFileException,
)
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    EvidenceNotFoundException,
    FinancialEntryNotFoundException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)


MAX_SIGNED_URL_TTL_SECONDS = 300

_EXTENSION_TO_MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}


def derive_mime_type_from_path(storage_path: str) -> str:
    """Deterministically derives MIME type from validated storage path extension."""
    _, ext = os.path.splitext((storage_path or "").strip().lower())
    return _EXTENSION_TO_MIME.get(ext, "application/octet-stream")


@dataclass(frozen=True)
class EvidenceUrlDTO:
    url: str
    expires_in_seconds: int
    mime_type: str
    file_name: str


@dataclass(frozen=True)
class EvidenceFileDTO:
    content: bytes
    mime_type: str
    file_name: str


class GetMovementEvidenceUrlUseCase:
    """Authorizes and resolves short-lived private access to a movement's original receipt/document.

    Strictly preserves DIP by checking ``file_storage.supports_direct_signed_urls`` rather than
    inspecting concrete adapter classes.
    """

    def __init__(
        self,
        household_repo: HouseholdRepository,
        financial_entry_repo: FinancialEntryRepository,
        file_storage: FileStorage,
    ) -> None:
        self.household_repo = household_repo
        self.financial_entry_repo = financial_entry_repo
        self.file_storage = file_storage

    def get_evidence_url(
        self,
        household_id: str,
        entry_id: str,
        user_id: str,
        expires_in_seconds: int = MAX_SIGNED_URL_TTL_SECONDS,
    ) -> EvidenceUrlDTO:
        storage_path, file_name, mime_type = self._authorize_and_resolve_path(
            household_id=household_id,
            entry_id=entry_id,
            user_id=user_id,
        )
        ttl = min(max(1, int(expires_in_seconds)), MAX_SIGNED_URL_TTL_SECONDS)

        if self.file_storage.supports_direct_signed_urls:
            try:
                url = self.file_storage.get_signed_url(storage_path, expires_in_seconds=ttl)
            except (FileNotFoundStorageException, FileNotFoundError) as exc:
                raise EvidenceNotFoundException("El archivo del comprobante no está disponible.") from exc
        else:
            url = f"/api/households/{household_id}/movements/{entry_id}/evidence-file"

        return EvidenceUrlDTO(
            url=url,
            expires_in_seconds=ttl,
            mime_type=mime_type,
            file_name=file_name,
        )

    def get_evidence_file(
        self,
        household_id: str,
        entry_id: str,
        user_id: str,
    ) -> EvidenceFileDTO:
        storage_path, file_name, mime_type = self._authorize_and_resolve_path(
            household_id=household_id,
            entry_id=entry_id,
            user_id=user_id,
        )
        if self.file_storage.supports_direct_signed_urls:
            raise EvidenceNotFoundException(
                "El comprobante debe consultarse mediante enlace temporal firmado."
            )
        try:
            content = self.file_storage.get_file(storage_path)
        except (FileNotFoundStorageException, InvalidFileException, FileNotFoundError) as exc:
            raise EvidenceNotFoundException("El archivo del comprobante no está disponible.") from exc

        return EvidenceFileDTO(
            content=content,
            mime_type=mime_type,
            file_name=file_name,
        )

    def _authorize_and_resolve_path(
        self,
        *,
        household_id: str,
        entry_id: str,
        user_id: str,
    ) -> Tuple[str, str, str]:
        household = self.household_repo.get_by_id(household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {household_id} not found")
        if not household.is_member(user_id):
            raise UnauthorizedHouseholdAccessException(
                "No tienes permiso para ver comprobantes de este hogar."
            )

        entry = self.financial_entry_repo.get_by_id(household_id, entry_id)
        if not entry:
            raise FinancialEntryNotFoundException(f"Movement {entry_id} not found")

        storage_path = entry.source_reference.storage_path if entry.source_reference else None
        if not storage_path or not isinstance(storage_path, str):
            raise EvidenceNotFoundException("Este movimiento no tiene un comprobante adjunto.")

        normalized = storage_path.replace("\\", "/")
        if (
            "\x00" in normalized
            or normalized.startswith("/")
            or ".." in normalized.split("/")
            or not normalized.startswith(f"{household_id}/")
        ):
            raise UnauthorizedHouseholdAccessException(
                "La ruta del comprobante no pertenece a este hogar."
            )

        file_name = os.path.basename(normalized) or "comprobante"
        mime_type = derive_mime_type_from_path(normalized)
        return normalized, file_name, mime_type
