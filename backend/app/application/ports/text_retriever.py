from dataclasses import dataclass, field
from typing import Any, Dict, List, Protocol


@dataclass(frozen=True)
class TextSearchResult:
    chunk_id: str
    source_item_id: str
    content: str
    metadata: Dict[str, Any]
    score: float


class TextRetriever(Protocol):
    """Port for keyword and full text search over ingested document chunks."""

    def search_text(
        self,
        household_id: str,
        query: str,
        top_k: int = 5,
    ) -> List[TextSearchResult]:
        """Searches document chunks using text search, strictly filtered by household."""
        ...
