from dataclasses import dataclass
from typing import Optional
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.shared.exceptions import InvalidSourceReferenceException


@dataclass(frozen=True)
class SourceReference:
    """Stable reference to original raw source item or receipt image."""

    source_item_id: str
    original_text: str
    storage_path: Optional[str] = None
    line_number: Optional[int] = None
    source_type: Optional[SourceType] = None
    sender: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.source_item_id or not isinstance(self.source_item_id, str):
            raise InvalidSourceReferenceException("source_item_id must be a non-empty string.")
        if not isinstance(self.original_text, str):
            raise InvalidSourceReferenceException("original_text must be a string.")
        if self.line_number is not None and self.line_number < 1:
            raise InvalidSourceReferenceException("line_number must be greater than or equal to 1.")
        if self.source_type is not None and not isinstance(self.source_type, SourceType):
            raise InvalidSourceReferenceException("source_type must be a valid SourceType enum.")

    def __str__(self) -> str:
        return f"Source[{self.source_item_id}] (len: {len(self.original_text)})"
