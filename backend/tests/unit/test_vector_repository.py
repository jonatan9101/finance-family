import pytest
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.tests.async_helper import run_sync


@pytest.fixture
def test_env():
    db = Database(":memory:")
    db.create_tables()

    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    vector_repo = SqlVectorRepository(db)

    h1 = Household.create(name="Hogar 1", creator_user_id="user-1")
    h2 = Household.create(name="Hogar 2", creator_user_id="user-2")
    hh_repo.save(h1)
    hh_repo.save(h2)

    b1 = ImportBatch.create(h1.id, SourceType.WHATSAPP_TEXT, "chat1.txt")
    b2 = ImportBatch.create(h2.id, SourceType.WHATSAPP_TEXT, "chat2.txt")
    batch_repo.save(b1)
    batch_repo.save(b2)

    item1 = SourceItem(id="", household_id=h1.id, import_batch_id=b1.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Pagué 45.000")
    item2 = SourceItem(id="", household_id=h1.id, import_batch_id=b1.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Salario 1500000")
    item3 = SourceItem(id="", household_id=h2.id, import_batch_id=b2.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Info privada")
    source_repo.save_all([item1, item2, item3])

    return {
        "vector_repo": vector_repo,
        "h1": h1,
        "h2": h2,
        "item1": item1,
        "item2": item2,
        "item3": item3,
    }


def test_vector_storage_and_search(test_env: dict) -> None:
    vector_repo = test_env["vector_repo"]
    h1 = test_env["h1"]
    item1 = test_env["item1"]
    item2 = test_env["item2"]

    embedder = MockEmbeddingAdapter(dimension=128)

    chunk1 = DocumentChunk(
        id="",
        household_id=h1.id,
        source_item_id=item1.id,
        content="Pagué 45.000 de mercado en el Éxito",
        chunk_index=0,
    )
    chunk2 = DocumentChunk(
        id="",
        household_id=h1.id,
        source_item_id=item2.id,
        content="Me consignaron 1.500.000 de salario",
        chunk_index=0,
    )

    embs = run_sync(embedder.embed([chunk1.content, chunk2.content]))
    vector_repo.save_embeddings(
        household_id=h1.id,
        chunks=[chunk1, chunk2],
        embeddings=embs,
        model_name="mock-embed",
        model_version="1",
    )

    # Search for market expense
    query_emb = run_sync(embedder.embed(["cuánto gasté en mercado"]))[0]
    results = vector_repo.search_similar(household_id=h1.id, query_embedding=query_emb, top_k=2)

    assert len(results) == 2
    # Market chunk should have higher similarity than salary chunk
    assert results[0].chunk_id == chunk1.id
    assert results[0].similarity > 0.0


def test_vector_isolation_between_households(test_env: dict) -> None:
    vector_repo = test_env["vector_repo"]
    h1 = test_env["h1"]
    h2 = test_env["h2"]
    item1 = test_env["item1"]
    item3 = test_env["item3"]

    embedder = MockEmbeddingAdapter(dimension=128)

    chunk_hh1 = DocumentChunk(
        id="",
        household_id=h1.id,
        source_item_id=item1.id,
        content="Información confidencial de Hogar 1",
    )
    chunk_hh2 = DocumentChunk(
        id="",
        household_id=h2.id,
        source_item_id=item3.id,
        content="Información privada de Hogar 2",
    )

    embs = run_sync(embedder.embed([chunk_hh1.content, chunk_hh2.content]))
    vector_repo.save_embeddings(h1.id, [chunk_hh1], [embs[0]], "mock-embed", "1")
    vector_repo.save_embeddings(h2.id, [chunk_hh2], [embs[1]], "mock-embed", "1")

    # Querying from Hogar 1 MUST NEVER return Hogar 2's chunks
    query_hh1 = run_sync(embedder.embed(["privada"]))[0]
    results_hh1 = vector_repo.search_similar(household_id=h1.id, query_embedding=query_hh1)

    assert len(results_hh1) == 1
    assert results_hh1[0].chunk_id == chunk_hh1.id
    assert all(r.chunk_id != chunk_hh2.id for r in results_hh1)
