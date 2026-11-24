from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol


@dataclass(frozen=True)
class HybridSearchResult:
    chunk_id: str
    source_item_id: str
    content: str
    metadata: Dict[str, Any]
    combined_score: float
    vector_rank: Optional[int] = None
    text_rank: Optional[int] = None
    citation: str = ""


class Retriever(Protocol):
    """Port for hybrid semantic and keyword retrieval."""

    async def retrieve(
        self,
        household_id: str,
        query: str,
        top_k: int = 5,
    ) -> List[HybridSearchResult]:
        """Performs hybrid retrieval returning ordered results with citations."""
        ...
