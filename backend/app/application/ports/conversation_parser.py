from typing import List, Protocol
from backend.app.domain.source_item.source_item import SourceItem


class ConversationParser(Protocol):
    """Port for parsing raw exported conversations into domain SourceItems."""

    def parse(self, text: str, household_id: str, import_batch_id: str) -> List[SourceItem]:
        """Parse raw export text into an ordered list of SourceItem entities."""
        ...
