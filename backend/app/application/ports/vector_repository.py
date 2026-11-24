from dataclasses import dataclass, field
from typing import Any, Dict, List, Protocol
from backend.app.domain.document_chunk.document_chunk import DocumentChunk


@dataclass(frozen=True)
class VectorSearchResult:
    chunk_id: str
    source_item_id: str
    content: str
    metadata: Dict[str, Any]
    similarity: float


class VectorRepository(Protocol):
    """Port for vector storage and semantic similarity search."""

    def save_embeddings(
        self,
        household_id: str,
        chunks: List[DocumentChunk],
        embeddings: List[List[float]],
        model_name: str,
        model_version: str,
    ) -> None:
        """Stores chunks and their corresponding embedding vectors."""
        ...

    def search_similar(
        self,
        household_id: str,
        query_embedding: List[float],
        top_k: int = 5,
        threshold: float = 0.0,
    ) -> List[VectorSearchResult]:
        """Searches for chunks with highest cosine similarity, strictly isolated by household."""
        ...
