import re
from typing import List
import unicodedata
from backend.app.application.ports.text_retriever import TextRetriever, TextSearchResult
from backend.app.infrastructure.persistence.database import Database, is_valid_uuid, to_json_dict, to_str


class SqlTextRetriever(TextRetriever):
    """Dual SQLite & PostgreSQL Spanish FTS Text Retriever with strict household isolation."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def search_text(
        self,
        household_id: str,
        query: str,
        top_k: int = 5,
    ) -> List[TextSearchResult]:
        if self.db.is_postgres:
            return self._search_text_postgres(household_id, query, top_k)

        clean_query = self._normalize_text(query)
        query_terms = [t for t in clean_query.split() if len(t) > 2]
        if not query_terms:
            return []

        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, source_item_id, content, metadata_json
                FROM document_chunks
                WHERE household_id = ?;
                """,
                (household_id,),
            ).fetchall()

        results: List[TextSearchResult] = []
        for row in rows:
            content_norm = self._normalize_text(row["content"])
            score = self._compute_score(content_norm, query_terms)
            if score > 0.0:
                results.append(
                    TextSearchResult(
                        chunk_id=str(row["id"]),
                        source_item_id=to_str(row["source_item_id"]) or "",
                        content=row["content"],
                        metadata=to_json_dict(row["metadata_json"]),
                        score=round(score, 4),
                    )
                )

        results.sort(key=lambda x: x.score, reverse=True)
        return results[:top_k]

    def _search_text_postgres(
        self,
        household_id: str,
        query: str,
        top_k: int,
    ) -> List[TextSearchResult]:
        if not query or not query.strip():
            return []
        if not is_valid_uuid(household_id):
            return []

        with self.db.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, source_item_id, content, metadata, rank
                FROM public.text_search_document_chunks(%s, %s::int, %s::uuid);
                """,
                (query.strip(), int(top_k), household_id),
            ).fetchall()

        return [
            TextSearchResult(
                chunk_id=str(row["id"]),
                source_item_id=to_str(row["source_item_id"]) or "",
                content=row["content"],
                metadata=to_json_dict(row["metadata"]),
                score=round(float(row["rank"]), 4),
            )
            for row in rows
        ]

    def _normalize_text(self, text: str) -> str:
        # Strip accents and lower case for Spanish search matching (e.g. éxito -> exito)
        nfkd = unicodedata.normalize("NFKD", text)
        no_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
        return no_accents.lower()

    def _compute_score(self, content: str, terms: List[str]) -> float:
        score = 0.0
        words = re.findall(r"\w+", content)
        if not words:
            return 0.0

        for term in terms:
            count = words.count(term)
            if count > 0:
                score += count * 1.5
            elif any(w.startswith(term) or term in w for w in words):
                score += 0.8
        return score
