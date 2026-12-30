import json
import math
from typing import List
import uuid
from backend.app.application.ports.vector_repository import VectorRepository, VectorSearchResult
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.infrastructure.persistence.database import Database, is_valid_uuid, to_json_dict, to_str


class SqlVectorRepository(VectorRepository):
    """Dual SQLite & PostgreSQL pgvector Vector Repository with strict household isolation."""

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

        if self.db.is_postgres:
            self._save_embeddings_postgres(household_id, chunks, embeddings, model_name, model_version)
            return

        with self.db.connect(write=True) as conn:
            for chunk, emb in zip(chunks, embeddings):
                conn.execute(
                    """
                    INSERT INTO document_chunks (
                        id, household_id, source_item_id, content, chunk_index,
                        metadata_json, content_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        content = excluded.content,
                        metadata_json = excluded.metadata_json,
                        content_hash = excluded.content_hash;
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

                conn.execute(
                    """
                    DELETE FROM document_embeddings
                    WHERE chunk_id = ? AND model_name = ? AND model_version = ?;
                    """,
                    (chunk.id, model_name, model_version),
                )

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

    def _save_embeddings_postgres(
        self,
        household_id: str,
        chunks: List[DocumentChunk],
        embeddings: List[List[float]],
        model_name: str,
        model_version: str,
    ) -> None:
        with self.db.connect(write=True) as conn:
            for chunk, emb in zip(chunks, embeddings):
                conn.execute(
                    """
                    INSERT INTO public.document_chunks (
                        id, household_id, source_item_id, content, chunk_index,
                        metadata, content_hash, created_at
                    ) VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s)
                    ON CONFLICT (id) DO UPDATE SET
                        content = EXCLUDED.content,
                        metadata = EXCLUDED.metadata,
                        content_hash = EXCLUDED.content_hash;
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

                conn.execute(
                    """
                    DELETE FROM public.document_embeddings
                    WHERE chunk_id = %s AND model_name = %s AND model_version = %s;
                    """,
                    (chunk.id, model_name, model_version),
                )

                emb_id = str(uuid.uuid4())
                conn.execute(
                    """
                    INSERT INTO public.document_embeddings (
                        id, chunk_id, embedding, model_name, model_version, created_at
                    ) VALUES (%s, %s, %s::vector, %s, %s, %s);
                    """,
                    (
                        emb_id,
                        chunk.id,
                        self._format_pgvector(emb),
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
        if self.db.is_postgres:
            return self._search_similar_postgres(household_id, query_embedding, top_k, threshold)

        with self.db.connect() as conn:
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
                        chunk_id=str(row["id"]),
                        source_item_id=to_str(row["source_item_id"]) or "",
                        content=row["content"],
                        metadata=to_json_dict(row["metadata_json"]),
                        similarity=round(sim, 4),
                    )
                )

        results.sort(key=lambda x: x.similarity, reverse=True)
        return results[:top_k]

    def _search_similar_postgres(
        self,
        household_id: str,
        query_embedding: List[float],
        top_k: int,
        threshold: float,
    ) -> List[VectorSearchResult]:
        if not is_valid_uuid(household_id):
            return []

        vec_literal = self._format_pgvector(query_embedding)
        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, chunk_id, source_item_id, content, metadata, similarity
                FROM public.match_document_chunks(%s::vector, %s::double precision, %s::int, %s::uuid);
                """,
                (vec_literal, float(threshold), int(top_k), household_id),
            ).fetchall()

        results: List[VectorSearchResult] = []
        for row in rows:
            sim_val = row["similarity"]
            if sim_val is None or math.isnan(float(sim_val)):
                continue
            results.append(
                VectorSearchResult(
                    chunk_id=str(row["chunk_id"]),
                    source_item_id=to_str(row["source_item_id"]) or "",
                    content=row["content"],
                    metadata=to_json_dict(row["metadata"]),
                    similarity=round(float(sim_val), 4),
                )
            )
        return results

    @staticmethod
    def _format_pgvector(embedding: List[float]) -> str:
        return "[" + ",".join(f"{float(x):.8f}" for x in embedding) + "]"

    def _cosine_similarity(self, vec_a: List[float], vec_b: List[float]) -> float:
        if len(vec_a) != len(vec_b):
            return 0.0
        dot = sum(a * b for a, b in zip(vec_a, vec_b))
        norm_a = math.sqrt(sum(a * a for a, b in zip(vec_a, vec_b)))
        norm_b = math.sqrt(sum(b * b for a, b in zip(vec_a, vec_b)))
        if norm_a == 0 or norm_b == 0:
            return 0.0
        return dot / (norm_a * norm_b)
