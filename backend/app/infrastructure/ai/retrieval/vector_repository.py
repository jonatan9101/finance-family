import json
import math
from typing import Any, Dict, List
import uuid
from backend.app.application.ports.vector_repository import VectorRepository, VectorSearchResult
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.infrastructure.persistence.database import Database


class SqlVectorRepository(VectorRepository):
    """SQL & pgvector compatible Vector Repository with strict household isolation."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save_embeddings(
        self,
        household_id: str,
        chunks: List[DocumentChunk],
        embeddings: List[List[float]],
        model_name: str,
        model_version: str,
    ) -> None:
        if len(chunks) != len(embeddings):
            raise ValueError(f"Chunks count ({len(chunks)}) must match embeddings count ({len(embeddings)})")

        conn = self.db.get_connection()
        with conn:
            for chunk, emb in zip(chunks, embeddings):
                # 1. Upsert document_chunk
                conn.execute(
                    """
                    INSERT INTO document_chunks (
                        id, household_id, source_item_id, content, chunk_index,
                        metadata_json, content_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        content = excluded.content,
                        metadata_json = excluded.metadata_json;
                    """,
                    (
                        chunk.id,
                        household_id,
                        chunk.source_item_id,
                        chunk.content,
                        chunk.chunk_index,
                        json.dumps(chunk.metadata),
                        chunk.content_hash,
                        chunk.created_at.isoformat(),
                    ),
                )

                # 2. Upsert document_embeddings
                emb_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO document_embeddings (
                        id, chunk_id, embedding_json, model_name, model_version, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (
                        emb_id,
                        chunk.id,
                        json.dumps(emb),
                        model_name,
                        model_version,
                        chunk.created_at.isoformat(),
                    ),
                )

    def search_similar(
        self,
        household_id: str,
        query_embedding: List[float],
        top_k: int = 5,
        threshold: float = -1.0,
    ) -> List[VectorSearchResult]:
        conn = self.db.get_connection()

        # Query all chunks and embeddings strictly belonging to household_id
        rows = conn.execute(
            """
            SELECT dc.id, dc.source_item_id, dc.content, dc.metadata_json, de.embedding_json
            FROM document_chunks dc
            JOIN document_embeddings de ON dc.id = de.chunk_id
            WHERE dc.household_id = ?;
            """,
            (household_id,),
        ).fetchall()

        results: List[VectorSearchResult] = []
        for row in rows:
            vec = json.loads(row["embedding_json"])
            sim = self._cosine_similarity(query_embedding, vec)
            if sim >= threshold:
                results.append(
                    VectorSearchResult(
                        chunk_id=row["id"],
                        source_item_id=row["source_item_id"],
                        content=row["content"],
                        metadata=json.loads(row["metadata_json"]),
                        similarity=round(sim, 4),
                    )
                )

        results.sort(key=lambda x: x.similarity, reverse=True)
        return results[:top_k]

    def _cosine_similarity(self, vec_a: List[float], vec_b: List[float]) -> float:
        if len(vec_a) != len(vec_b):
            return 0.0
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a, b in zip(vec_a, vec_b)))
        norm_b = math.sqrt(sum(b * b for a, b in zip(vec_a, vec_b)))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)
