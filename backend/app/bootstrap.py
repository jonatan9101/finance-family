import os
from dataclasses import dataclass
from typing import Optional
from backend.app.application.ports.conversation_parser import ConversationParser
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.file_storage import FileStorage
from backend.app.application.ports.image_text_extractor import ImageTextExtractor
from backend.app.application.ports.llm_provider import LLMProvider
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.application.ports.retriever import Retriever
from backend.app.application.ports.text_retriever import TextRetriever
from backend.app.application.ports.vector_repository import VectorRepository
from backend.app.application.use_cases.exports.export_movements_csv_use_case import ExportMovementsCsvUseCase
from backend.app.application.use_cases.financial_entries import (
    ApproveFinancialEntryUseCase,
    CorrectFinancialEntryUseCase,
    DiscardFinancialEntryUseCase,
    GetFinancialReportUseCase,
)
from backend.app.application.use_cases.imports.import_receipt_use_case import ImportReceiptUseCase
from backend.app.application.use_cases.imports.import_whatsapp_use_case import ImportWhatsAppUseCase
from backend.app.application.use_cases.questions.answer_question_use_case import AnswerQuestionUseCase
from backend.app.infrastructure.ai.embeddings.external_embeddings import ExternalEmbeddingAdapter
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.knowledge.document_chunker import DocumentChunker
from backend.app.infrastructure.ai.llm.external_llm import ExternalLLMAdapter
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.app.infrastructure.ai.retrieval.hybrid_retriever import HybridRetriever
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.ocr.mock_ocr import MockImageTextExtractor
from backend.app.infrastructure.ocr.tesseract_extractor import TesseractImageTextExtractor
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter
from backend.app.infrastructure.whatsapp.whatsapp_parser import WhatsAppTxtParser


@dataclass
class AppContainer:
    db: Database
    household_repo: HouseholdRepository
    batch_repo: ImportBatchRepository
    source_item_repo: SourceItemRepository
    financial_entry_repo: FinancialEntryRepository
    file_storage: FileStorage
    parser: ConversationParser
    ocr_extractor: ImageTextExtractor
    llm_provider: LLMProvider
    embedding_provider: EmbeddingProvider
    chunker: DocumentChunker
    vector_repo: VectorRepository
    text_retriever: TextRetriever
    retriever: Retriever
    extractor: HybridFinancialExtractor

    # Use cases
    approve_entry_uc: ApproveFinancialEntryUseCase
    correct_entry_uc: CorrectFinancialEntryUseCase
    discard_entry_uc: DiscardFinancialEntryUseCase
    get_report_uc: GetFinancialReportUseCase
    import_whatsapp_uc: ImportWhatsAppUseCase
    import_receipt_uc: ImportReceiptUseCase
    answer_question_uc: AnswerQuestionUseCase
    export_csv_uc: ExportMovementsCsvUseCase


_container: Optional[AppContainer] = None


def _load_backend_dotenv() -> None:
    """Loads key=value pairs from backend/.env into os.environ if not already set."""
    env_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
    if not os.path.isfile(env_path):
        return
    with open(env_path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and value and key not in os.environ:
                os.environ[key] = value


def build_container(
    db_path: Optional[str] = None,
    storage_dir: Optional[str] = None,
    force_mock_ai: bool = False,
) -> AppContainer:
    """Builds and wires up the application dependency graph (Hexagonal composition root)."""
    if not force_mock_ai:
        _load_backend_dotenv()
    db_file = db_path or os.getenv("DATABASE_PATH", "finance_family.db")
    db = Database(db_path=db_file)
    db.create_tables()

    upload_dir = storage_dir or os.getenv("UPLOAD_DIR", "uploads")
    file_storage = LocalStorageAdapter(base_dir=upload_dir)

    household_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_item_repo = SqlSourceItemRepository(db)
    financial_entry_repo = SqlFinancialEntryRepository(db)
    vector_repo = SqlVectorRepository(db)
    text_retriever = SqlTextRetriever(db)

    # Parser & OCR
    parser = WhatsAppTxtParser()
    ocr_env = os.getenv("USE_MOCK_OCR")
    if force_mock_ai or (ocr_env is not None and ocr_env.lower() == "true"):
        ocr_extractor: ImageTextExtractor = MockImageTextExtractor()
    else:
        tesseract_extractor = TesseractImageTextExtractor()
        ocr_extractor = tesseract_extractor if tesseract_extractor.is_available() else MockImageTextExtractor()

    # AI Providers
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    llm_key = os.getenv("LLM_API_KEY", "").strip() or gemini_key
    emb_key = os.getenv("EMBEDDING_API_KEY", "").strip() or gemini_key
    ai_env = os.getenv("USE_MOCK_AI")
    use_mock_ai = force_mock_ai or (ai_env is not None and ai_env.lower() == "true")

    if use_mock_ai or not llm_key:
        llm_provider: LLMProvider = MockLLMAdapter()
    else:
        default_base = (
            "https://generativelanguage.googleapis.com/v1beta/openai"
            if gemini_key and not os.getenv("LLM_BASE_URL")
            else "https://api.openai.com/v1"
        )
        default_model = "gemini-3.5-flash-lite" if "generativelanguage.googleapis.com" in os.getenv("LLM_BASE_URL", default_base) else "gpt-4o-mini"
        llm_provider = ExternalLLMAdapter(
            api_key=llm_key,
            model=os.getenv("LLM_MODEL", default_model),
            base_url=os.getenv("LLM_BASE_URL", default_base),
        )

    if use_mock_ai or not emb_key:
        embedding_provider: EmbeddingProvider = MockEmbeddingAdapter(dimension=1536)
    else:
        default_emb_base = (
            "https://generativelanguage.googleapis.com/v1beta/openai"
            if gemini_key and not os.getenv("EMBEDDING_BASE_URL")
            else "https://api.openai.com/v1"
        )
        default_emb_model = (
            "gemini-embedding-001"
            if "generativelanguage.googleapis.com" in os.getenv("EMBEDDING_BASE_URL", default_emb_base)
            else "text-embedding-3-small"
        )
        embedding_provider = ExternalEmbeddingAdapter(
            api_key=emb_key,
            model=os.getenv("EMBEDDING_MODEL", default_emb_model),
            dimension=int(os.getenv("EMBEDDING_DIMENSION", "1536")),
            base_url=os.getenv("EMBEDDING_BASE_URL", default_emb_base),
        )

    chunker = DocumentChunker()
    retriever = HybridRetriever(
        embedding_provider=embedding_provider,
        vector_repo=vector_repo,
        text_retriever=text_retriever,
    )
    extractor = HybridFinancialExtractor(llm_provider=llm_provider)

    # Use Cases
    approve_entry_uc = ApproveFinancialEntryUseCase(household_repo, financial_entry_repo)
    correct_entry_uc = CorrectFinancialEntryUseCase(household_repo, financial_entry_repo)
    discard_entry_uc = DiscardFinancialEntryUseCase(household_repo, financial_entry_repo)
    get_report_uc = GetFinancialReportUseCase(household_repo, financial_entry_repo)
    import_whatsapp_uc = ImportWhatsAppUseCase(
        household_repo=household_repo,
        batch_repo=batch_repo,
        source_item_repo=source_item_repo,
        financial_entry_repo=financial_entry_repo,
        parser=parser,
        extractor=extractor,
        chunker=chunker,
        vector_repo=vector_repo,
        embedding_provider=embedding_provider,
    )
    import_receipt_uc = ImportReceiptUseCase(
        household_repo=household_repo,
        batch_repo=batch_repo,
        source_item_repo=source_item_repo,
        financial_entry_repo=financial_entry_repo,
        file_storage=file_storage,
        ocr_extractor=ocr_extractor,
        extractor=extractor,
        chunker=chunker,
        vector_repo=vector_repo,
        embedding_provider=embedding_provider,
    )
    answer_question_uc = AnswerQuestionUseCase(
        household_repo=household_repo,
        financial_entry_repo=financial_entry_repo,
        retriever=retriever,
        llm_provider=llm_provider,
    )
    export_csv_uc = ExportMovementsCsvUseCase(
        household_repo=household_repo,
        financial_entry_repo=financial_entry_repo,
    )

    return AppContainer(
        db=db,
        household_repo=household_repo,
        batch_repo=batch_repo,
        source_item_repo=source_item_repo,
        financial_entry_repo=financial_entry_repo,
        file_storage=file_storage,
        parser=parser,
        ocr_extractor=ocr_extractor,
        llm_provider=llm_provider,
        embedding_provider=embedding_provider,
        chunker=chunker,
        vector_repo=vector_repo,
        text_retriever=text_retriever,
        retriever=retriever,
        extractor=extractor,
        approve_entry_uc=approve_entry_uc,
        correct_entry_uc=correct_entry_uc,
        discard_entry_uc=discard_entry_uc,
        get_report_uc=get_report_uc,
        import_whatsapp_uc=import_whatsapp_uc,
        import_receipt_uc=import_receipt_uc,
        answer_question_uc=answer_question_uc,
        export_csv_uc=export_csv_uc,
    )


def get_container() -> AppContainer:
    global _container
    if _container is None:
        _container = build_container()
    return _container


def set_container(container: AppContainer) -> None:
    global _container
    _container = container
