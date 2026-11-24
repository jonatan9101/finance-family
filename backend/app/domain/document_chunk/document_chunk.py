from dataclasses import dataclass, field
from datetime import datetime, timezone
import hashlib
from typing import Any, Dict
import uuid
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass
class DocumentChunk:
    """DocumentChunk Entity.
    
    Technical entity representing a normalized textual fragment prepared
    for vector and full text search indexing.
    """

    id: str
    household_id: str
    source_item_id: str
    content: str
    chunk_index: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)
    content_hash: str = ""
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.household_id or not isinstance(self.household_id, str):
            raise InvariantViolationException("household_id must be a non-empty string.")
        if not self.source_item_id or not isinstance(self.source_item_id, str):
            raise InvariantViolationException("source_item_id must be a non-empty string.")
        if not self.content or not isinstance(self.content, str) or not self.content.strip():
            raise InvariantViolationException("Chunk content cannot be empty.")
        object.__setattr__(self, "content", self.content.strip())

        if not self.content_hash:
            computed = hashlib.sha256(self.content.encode("utf-8")).hexdigest()
            object.__setattr__(self, "content_hash", computed)
