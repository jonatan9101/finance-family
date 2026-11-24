from typing import List, Set
import pytest
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.retrieval.hybrid_retriever import HybridRetriever
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.tests.async_helper import run_sync


def compute_recall_at_k(retrieved_chunk_ids: List[str], ground_truth_chunk_ids: Set[str], k: int) -> float:
    """Academic evaluation helper for Recall@K."""
    top_k_ids = set(retrieved_chunk_ids[:k])
    if not ground_truth_chunk_ids:
        return 1.0
    relevant_retrieved = top_k_ids.intersection(ground_truth_chunk_ids)
    return len(relevant_retrieved) / len(ground_truth_chunk_ids)


@pytest.fixture
def hybrid_env():
    db = Database(":memory:")
    db.create_tables()

    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    vector_repo = SqlVectorRepository(db)
    text_retriever = SqlTextRetriever(db)
    embedder = MockEmbeddingAdapter(dimension=128)

    h = Household.create(name="Hogar RAG", creator_user_id="user-1")
    hh_repo.save(h)

    b = ImportBatch.create(h.id, SourceType.WHATSAPP_TEXT, "chat.txt")
    batch_repo.save(b)

    items = [
        SourceItem(id="item-1", household_id=h.id, import_batch_id=b.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Pagué 45.000 de mercado en el Éxito", sender="Juan", line_number=2),
        SourceItem(id="item-2", household_id=h.id, import_batch_id=b.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Me consignaron 1.500.000 de salario de la empresa", sender="María", line_number=3),
        SourceItem(id="item-3", household_id=h.id, import_batch_id=b.id, source_type=SourceType.IMAGE, original_text="recibo.jpg", extracted_text="FACTURA EPM ENERGÍA TOTAL $ 120.000", line_number=4),
    ]
    source_repo.save_all(items)

    chunks = [
        DocumentChunk(id="c-1", household_id=h.id, source_item_id="item-1", content="[Juan]: Pagué 45.000 de mercado en el Éxito", metadata={"sender": "Juan", "line_number": 2}),
        DocumentChunk(id="c-2", household_id=h.id, source_item_id="item-2", content="[María]: Me consignaron 1.500.000 de salario de la empresa", metadata={"sender": "María", "line_number": 3}),
        DocumentChunk(id="c-3", household_id=h.id, source_item_id="item-3", content="FACTURA EPM ENERGÍA TOTAL $ 120.000", metadata={"attachment_name": "recibo.jpg", "line_number": 4}),
    ]

    embs = run_sync(embedder.embed([c.content for c in chunks]))
    vector_repo.save_embeddings(h.id, chunks, embs, "mock-embed", "1")

    retriever = HybridRetriever(embedder, vector_repo, text_retriever)
    return {"retriever": retriever, "household_id": h.id}


def test_hybrid_retrieval_and_citations(hybrid_env: dict) -> None:
    retriever = hybrid_env["retriever"]
    hh_id = hybrid_env["household_id"]

    results = run_sync(retriever.retrieve(hh_id, query="cuánto pagué en el éxito mercado", top_k=2))

    assert len(results) >= 1
    top_hit = results[0]
    assert top_hit.chunk_id == "c-1"
    assert "Éxito" in top_hit.content
    assert top_hit.citation.startswith("[Fuente:")
    assert "Remitente: Juan" in top_hit.citation
    assert top_hit.combined_score > 0.0


def test_evaluable_recall_at_k(hybrid_env: dict) -> None:
    retriever = hybrid_env["retriever"]
    hh_id = hybrid_env["household_id"]

    results = run_sync(retriever.retrieve(hh_id, query="salario empresa", top_k=3))
    retrieved_ids = [r.chunk_id for r in results]

    # Ground truth: chunk "c-2" is the target
    recall_1 = compute_recall_at_k(retrieved_ids, {"c-2"}, k=1)
    recall_3 = compute_recall_at_k(retrieved_ids, {"c-2"}, k=3)

    assert recall_3 == 1.0
    assert recall_1 in (0.0, 1.0)
