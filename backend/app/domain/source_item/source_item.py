from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from typing import Optional
import uuid
from backend.app.domain.shared.enums import ProcessingStatus, SourceType
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass
class SourceItem:
    """SourceItem Entity.
    
    Represents an atomic ingested record (e.g., WhatsApp message line or receipt image).
    Maintains provenance, content hash, original text, and timestamp.
    """

    id: str
    household_id: str
    import_batch_id: str
    source_type: SourceType
    original_text: str
    sender: Optional[str] = None
    occurred_at: Optional[datetime] = None
    extracted_text: Optional[str] = None
    storage_path: Optional[str] = None
    content_hash: str = ""
    processing_status: ProcessingStatus = ProcessingStatus.PENDING
    line_number: Optional[int] = None
    is_system_message: bool = False
    attachment_name: Optional[str] = None
    external_message_id: Optional[str] = None
    media_group_id: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.household_id or not isinstance(self.household_id, str):
            raise InvariantViolationException("household_id must be a non-empty string.")
        if not self.import_batch_id or not isinstance(self.import_batch_id, str):
            raise InvariantViolationException("import_batch_id must be a non-empty string.")
        if not self.content_hash:
            # Generate deterministic content hash
            hash_input = f"{self.sender or ''}:{self.occurred_at or ''}:{self.original_text.strip()}"
            computed = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
            object.__setattr__(self, "content_hash", computed)

    def mark_processed(self, extracted_text: Optional[str] = None) -> None:
        self.processing_status = ProcessingStatus.PROCESSED
        if extracted_text:
            self.extracted_text = extracted_text

    def mark_failed(self) -> None:
        self.processing_status = ProcessingStatus.FAILED
