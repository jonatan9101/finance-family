from typing import List, Optional, Protocol
from backend.app.domain.source_item.source_item import SourceItem


class SourceItemRepository(Protocol):
    """Port for SourceItem persistence."""

    def save(self, item: SourceItem) -> None:
        """Saves a single source item."""
        ...

    def save_all(self, items: List[SourceItem]) -> None:
        """Batch saves source items efficiently."""
        ...

    def get_by_id(self, household_id: str, item_id: str) -> Optional[SourceItem]:
        """Retrieves a source item enforcing household isolation."""
        ...

    def list_by_batch(self, household_id: str, batch_id: str) -> List[SourceItem]:
        """Lists all source items belonging to an import batch."""
        ...

    def find_by_content_hash(self, household_id: str, content_hash: str) -> Optional[SourceItem]:
        """Finds an existing source item with the exact content_hash within the household."""
        ...

    def find_by_extracted_substring(self, household_id: str, token: str) -> Optional[SourceItem]:
        """Finds an existing receipt/document source item whose OCR/PDF text contains a unique voucher token."""
        ...

    def find_by_external_message_id(
        self, household_id: str, external_message_id: str
    ) -> Optional[SourceItem]:
        """Finds an existing source item by external messaging ID (e.g. telegram:<chat_id>:<msg_id>) within household."""
        ...

    def find_recent_caption_by_media_group(
        self, household_id: str, media_group_id: str
    ) -> Optional[str]:
        """Finds the most recent non-empty caption recorded for a media_group_id within the household."""
        ...
