from typing import Optional, Protocol
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.source_item.source_item import SourceItem


class FinancialExtractor(Protocol):
    """Application port for extracting candidate financial entries from source items."""

    async def extract_candidate(self, source_item: SourceItem) -> Optional[FinancialEntry]:
        """Extracts a pending FinancialEntry candidate from a SourceItem, or None if not applicable."""
        ...
