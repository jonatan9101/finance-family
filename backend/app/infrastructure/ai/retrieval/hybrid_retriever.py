from typing import Any, Dict, List, Optional
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.retriever import HybridSearchResult, Retriever
from backend.app.application.ports.text_retriever import TextRetriever
from backend.app.application.ports.vector_repository import VectorRepository


class HybridRetriever(Retriever):
    """Hybrid Retriever combining pgvector semantic search and PostgreSQL text search using RRF."""

    def __init__(
        self,
        embedding_provider: EmbeddingProvider,
        vector_repo: VectorRepository,
        text_retriever: TextRetriever,
        rrf_k: int = 60,
    ) -> None:
        self.embedding_provider = embedding_provider
        self.vector_repo = vector_repo
        self.text_retriever = text_retriever
        self.rrf_k = rrf_k

    async def retrieve(
        self,
        household_id: str,
        query: str,
        top_k: int = 5,
    ) -> List[HybridSearchResult]:
        if not query.strip():
            return []

        # 1. Vector Search
        query_embeddings = await self.embedding_provider.embed([query])
        query_vector = query_embeddings[0] if query_embeddings else []
        vector_results = (
            self.vector_repo.search_similar(household_id, query_vector, top_k=top_k * 2)
            if query_vector
            else []
        )

        # 2. Text Search
        text_results = self.text_retriever.search_text(household_id, query, top_k=top_k * 2)

        # 3. Reciprocal Rank Fusion (RRF)
        fused_items: Dict[str, Dict[str, Any]] = {}

        for rank, v_res in enumerate(vector_results, start=1):
            rrf_score = 1.0 / (self.rrf_k + rank)
            fused_items[v_res.chunk_id] = {
                "chunk_id": v_res.chunk_id,
                "source_item_id": v_res.source_item_id,
                "content": v_res.content,
                "metadata": v_res.metadata,
                "vector_rank": rank,
                "text_rank": None,
                "score": rrf_score,
            }

        for rank, t_res in enumerate(text_results, start=1):
            rrf_score = 1.0 / (self.rrf_k + rank)
            if t_res.chunk_id in fused_items:
                fused_items[t_res.chunk_id]["score"] += rrf_score
                fused_items[t_res.chunk_id]["text_rank"] = rank
            else:
                fused_items[t_res.chunk_id] = {
                    "chunk_id": t_res.chunk_id,
                    "source_item_id": t_res.source_item_id,
                    "content": t_res.content,
                    "metadata": t_res.metadata,
                    "vector_rank": None,
                    "text_rank": rank,
                    "score": rrf_score,
                }

        # Convert to result list and sort by fused score
        sorted_candidates = sorted(fused_items.values(), key=lambda x: x["score"], reverse=True)

        results: List[HybridSearchResult] = []
        for item in sorted_candidates[:top_k]:
            citation = self._build_citation(item["metadata"], item["source_item_id"])
            results.append(
                HybridSearchResult(
                    chunk_id=item["chunk_id"],
                    source_item_id=item["source_item_id"],
                    content=item["content"],
                    metadata=item["metadata"],
                    combined_score=round(item["score"], 5),
                    vector_rank=item["vector_rank"],
                    text_rank=item["text_rank"],
                    citation=citation,
                )
            )

        return results

    def _build_citation(self, metadata: Dict[str, Any], source_item_id: str) -> str:
        sender = metadata.get("sender")
        occurred_at = metadata.get("occurred_at")
        line = metadata.get("line_number")
        attachment = metadata.get("attachment_name")

        parts = []
        if sender:
            parts.append(f"Remitente: {sender}")
        if occurred_at:
            parts.append(f"Fecha: {occurred_at[:10]}")
        if line:
            parts.append(f"Línea: {line}")
        if attachment:
            parts.append(f"Adjunto: {attachment}")

        details = ", ".join(parts) if parts else f"Item {source_item_id[:8]}"
        return f"[Fuente: {details}]"
