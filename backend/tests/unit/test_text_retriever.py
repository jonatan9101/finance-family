import json
import pytest
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository


@pytest.fixture
def test_env():
    db = Database(":memory:")
    db.create_tables()

    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    retriever = SqlTextRetriever(db)

    h1 = Household.create(name="Hogar 1", creator_user_id="user-1")
    h2 = Household.create(name="Hogar 2", creator_user_id="user-2")
    hh_repo.save(h1)
    hh_repo.save(h2)

    b1 = ImportBatch.create(h1.id, SourceType.WHATSAPP_TEXT, "chat1.txt")
    b2 = ImportBatch.create(h2.id, SourceType.WHATSAPP_TEXT, "chat2.txt")
    batch_repo.save(b1)
    batch_repo.save(b2)

    item1 = SourceItem(id="item-1", household_id=h1.id, import_batch_id=b1.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Pagué el mercado en el Éxito")
    item2 = SourceItem(id="item-2", household_id=h1.id, import_batch_id=b1.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Pagamos la mensualidad del colegio de los niños")
    item3 = SourceItem(id="item-3", household_id=h2.id, import_batch_id=b2.id, source_type=SourceType.WHATSAPP_TEXT, original_text="Mercado secreto de Hogar 2")
    source_repo.save_all([item1, item2, item3])

    # Insert document chunks
    conn = db.get_connection()
    with conn:
        for it in [item1, item2, item3]:
            conn.execute(
                """
                INSERT INTO document_chunks (id, household_id, source_item_id, content, chunk_index, metadata_json, content_hash, created_at)
                VALUES (?, ?, ?, ?, 0, '{}', 'hash', '2026-11-15T00:00:00');
                """,
                (f"chunk-{it.id}", it.household_id, it.id, it.original_text),
            )

    return {
        "retriever": retriever,
        "h1": h1,
        "h2": h2,
    }


def test_text_search_matching_and_accents(test_env: dict) -> None:
    retriever = test_env["retriever"]
    h1 = test_env["h1"]

    # Search with accent variation: "exito" should match "Éxito"
    results = retriever.search_text(household_id=h1.id, query="mercado exito")
    assert len(results) >= 1
    assert "Éxito" in results[0].content
    assert results[0].score > 0.0

    # Search for school
    results_colegio = retriever.search_text(household_id=h1.id, query="colegio niños")
    assert len(results_colegio) >= 1
    assert "colegio" in results_colegio[0].content


def test_text_search_household_isolation(test_env: dict) -> None:
    retriever = test_env["retriever"]
    h1 = test_env["h1"]
    h2 = test_env["h2"]

    # Search for "secreto" from Hogar 1 should return empty
    res1 = retriever.search_text(household_id=h1.id, query="secreto")
    assert len(res1) == 0

    # Search for "secreto" from Hogar 2 returns result
    res2 = retriever.search_text(household_id=h2.id, query="secreto")
    assert len(res2) == 1
    assert "Hogar 2" in res2[0].content
