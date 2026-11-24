from datetime import date, datetime
from decimal import Decimal
import pytest
from backend.tests.async_helper import run_sync
from backend.app.application.ports.repositories.financial_entry_repository import FinancialSummaryDTO
from backend.app.application.use_cases.exceptions import UnauthorizedHouseholdAccessException
from backend.app.application.use_cases.questions import (
    AnswerQuestionRequest,
    AnswerQuestionUseCase,
    INSUFFICIENT_EVIDENCE_MSG,
    QueryRouter,
    QueryType,
)
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import ImportStatus, MovementType, ReviewStatus, SourceType
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.app.infrastructure.ai.retrieval.hybrid_retriever import HybridRetriever
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository


@pytest.fixture
def test_setup():
    db = Database(db_path=":memory:")
    db.create_tables()
    household_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_item_repo = SqlSourceItemRepository(db)
    financial_entry_repo = SqlFinancialEntryRepository(db)
    vector_repo = SqlVectorRepository(db)
    text_retriever = SqlTextRetriever(db)
    embedding_provider = MockEmbeddingAdapter(dimension=1536)
    llm_provider = MockLLMAdapter()

    retriever = HybridRetriever(
        vector_repo=vector_repo,
        text_retriever=text_retriever,
        embedding_provider=embedding_provider,
    )

    # Create household & members
    household = Household.create(name="Hogar Test", creator_user_id="user-123")
    household_repo.save(household)

    # Create batch & source item
    batch = ImportBatch.create(
        household_id=household.id,
        source_type=SourceType.WHATSAPP_TEXT,
        original_filename="chat.txt",
    )
    batch.start_processing()
    batch_repo.save(batch)

    source_item = SourceItem(
        id="",
        household_id=household.id,
        import_batch_id=batch.id,
        source_type=SourceType.WHATSAPP_TEXT,
        original_text="Compré el mercado por 45.000 en el Éxito",
        sender="Carlos",
    )
    source_item_repo.save_all([source_item])

    # Insert document chunk
    chunk = DocumentChunk(
        id="",
        household_id=household.id,
        source_item_id=source_item.id,
        chunk_index=0,
        content="Compré el mercado por 45.000 en el Éxito",
        metadata={"sender": "Carlos", "source_name": "chat.txt", "timestamp": "2026-11-15T10:00:00"},
    )
    # Generate embedding for the chunk
    emb = run_sync(embedding_provider.embed([chunk.content]))[0]
    vector_repo.save_embeddings(
        household_id=household.id,
        chunks=[chunk],
        embeddings=[emb],
        model_name="mock-embed",
        model_version="1",
    )

    # Create approved financial entry
    entry = FinancialEntry.create_candidate(
        household_id=household.id,
        movement_type=MovementType.EXPENSE,
        amount=Money(45000, "COP"),
        transaction_date=TransactionDate("2026-11-15"),
        description="Mercado Éxito",
        category=Category("Alimentación"),
        source_item_id=source_item.id,
    )
    default_acc = household.get_default_account()
    entry.approve("user-123", account_id=default_acc.id)
    financial_entry_repo.save(entry)

    use_case = AnswerQuestionUseCase(
        household_repo=household_repo,
        financial_entry_repo=financial_entry_repo,
        retriever=retriever,
        llm_provider=llm_provider,
    )

    return {
        "household": household,
        "use_case": use_case,
        "financial_entry_repo": financial_entry_repo,
    }


def test_sql_query_answering(test_setup):
    use_case = test_setup["use_case"]
    household = test_setup["household"]

    req = AnswerQuestionRequest(
        household_id=household.id,
        user_id="user-123",
        question="¿Cuánto gastamos en total y cuál es el saldo?",
    )

    response = run_sync(use_case.execute(req))
    assert response.query_type == "sql"
    assert response.has_sufficient_evidence is True
    assert "45,000.00" in response.answer
    assert response.sql_data["total_expense"] == "45000.00"
    assert response.sql_data["approved_count"] == 1


def test_rag_query_with_citations(test_setup):
    use_case = test_setup["use_case"]
    household = test_setup["household"]

    req = AnswerQuestionRequest(
        household_id=household.id,
        user_id="user-123",
        question="¿Quién mencionó comprar en el Éxito según la conversación?",
    )

    response = run_sync(use_case.execute(req))
    assert response.query_type == "rag"
    assert response.has_sufficient_evidence is True
    assert len(response.citations) > 0
    assert response.citations[0].title_or_sender == "Carlos"


def test_rag_query_insufficient_evidence(test_setup):
    use_case = test_setup["use_case"]
    household = test_setup["household"]

    req = AnswerQuestionRequest(
        household_id=household.id,
        user_id="user-123",
        question="¿Cuánto pagamos de suscripción a un gimnasio en París?",
    )

    response = run_sync(use_case.execute(req))
    assert response.query_type == "rag"
    assert response.has_sufficient_evidence is False
    assert INSUFFICIENT_EVIDENCE_MSG in response.answer


def test_hybrid_query_combines_sql_and_rag(test_setup):
    use_case = test_setup["use_case"]
    household = test_setup["household"]

    req = AnswerQuestionRequest(
        household_id=household.id,
        user_id="user-123",
        question="¿Cuál es el total de gastos y qué se acordó sobre el mercado en la conversación?",
    )

    response = run_sync(use_case.execute(req))
    assert response.query_type == "hybrid"
    assert response.has_sufficient_evidence is True
    assert response.sql_data is not None
    assert response.sql_data["total_expense"] == "45000.00"
    assert len(response.citations) > 0


def test_unauthorized_user_blocked(test_setup):
    use_case = test_setup["use_case"]
    household = test_setup["household"]

    req = AnswerQuestionRequest(
        household_id=household.id,
        user_id="attacker-user-999",
        question="¿Cuánto gastamos?",
    )

    with pytest.raises(UnauthorizedHouseholdAccessException):
        run_sync(use_case.execute(req))
