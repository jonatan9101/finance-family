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
