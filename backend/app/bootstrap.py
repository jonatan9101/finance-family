import os
from dataclasses import dataclass
from typing import Optional
from backend.app.application.ports.conversation_parser import ConversationParser
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.file_storage import FileStorage
from backend.app.application.ports.financial_extractor import FinancialExtractor
from backend.app.application.ports.image_text_extractor import ImageTextExtractor
from backend.app.application.ports.llm_provider import LLMProvider
from backend.app.application.ports.messaging_gateway import (
    MessagingOutboundPort,
    MessagingUpdateSourcePort,
)
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.application.ports.repositories.messaging_sync_cursor_repository import (
    MessagingSyncCursorRepository,
)
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.application.ports.retriever import Retriever
from backend.app.application.ports.text_retriever import TextRetriever
from backend.app.application.ports.vector_repository import VectorRepository
from backend.app.application.services.document_chunker import DocumentChunker
from backend.app.application.services.extract_and_index_source_service import (
    ExtractAndIndexSourceService,
)
from backend.app.application.use_cases.channels.handle_telegram_channel_event_use_case import (
    HandleTelegramChannelEventUseCase,
)
from backend.app.application.use_cases.channels.ingest_telegram_message_use_case import (
    IngestTelegramMessageUseCase,
)
from backend.app.application.use_cases.channels.manage_telegram_channel_use_case import (
    ManageTelegramChannelUseCase,
)
from backend.app.application.use_cases.exports.export_movements_csv_use_case import ExportMovementsCsvUseCase
from backend.app.application.use_cases.financial_entries import (
    ApproveFinancialEntryUseCase,
    CorrectFinancialEntryUseCase,
    DiscardFinancialEntryUseCase,
    GetFinancialReportUseCase,
    GetMovementEvidenceUrlUseCase,
)
from backend.app.application.use_cases.households.manage_household_accounts_use_case import (
    ManageHouseholdAccountsUseCase,
)
from backend.app.application.use_cases.households.manage_household_members_use_case import (
    ManageHouseholdMembersUseCase,
)
from backend.app.application.use_cases.imports.import_receipt_use_case import ImportReceiptUseCase
from backend.app.application.use_cases.imports.import_whatsapp_use_case import ImportWhatsAppUseCase
from backend.app.application.use_cases.questions.answer_question_use_case import AnswerQuestionUseCase
from backend.app.infrastructure.ai.embeddings.external_embeddings import ExternalEmbeddingAdapter
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.llm.external_llm import ExternalLLMAdapter
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.app.infrastructure.ai.retrieval.hybrid_retriever import HybridRetriever
from backend.app.infrastructure.ai.retrieval.text_retriever import SqlTextRetriever
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.messaging.log_security import configure_messaging_log_security
from backend.app.infrastructure.messaging.mock_messaging_gateway import MockMessagingGateway
from backend.app.infrastructure.messaging.telegram_bot_api_adapter import TelegramBotApiAdapter
from backend.app.infrastructure.messaging.telegram_polling_worker import TelegramPollingWorker
from backend.app.infrastructure.ocr.mock_ocr import MockImageTextExtractor
from backend.app.infrastructure.ocr.pdf_and_ocr_extractor import PdfAndOcrTextExtractor
from backend.app.infrastructure.ocr.tesseract_extractor import TesseractImageTextExtractor
from backend.app.infrastructure.persistence.database import Database, is_postgres_url
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_messaging_sync_cursor_repository import (
    SqlMessagingSyncCursorRepository,
)
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter
from backend.app.infrastructure.storage.supabase_storage import SupabaseStorageAdapter
from backend.app.infrastructure.whatsapp.whatsapp_parser import WhatsAppTxtParser


@dataclass
class AppContainer:
    db: Database
    household_repo: HouseholdRepository
    batch_repo: ImportBatchRepository
    source_item_repo: SourceItemRepository
    financial_entry_repo: FinancialEntryRepository
    cursor_repo: MessagingSyncCursorRepository
    file_storage: FileStorage
    parser: ConversationParser
    ocr_extractor: ImageTextExtractor
    llm_provider: LLMProvider
    embedding_provider: EmbeddingProvider
    chunker: DocumentChunker
    vector_repo: VectorRepository
    text_retriever: TextRetriever
    retriever: Retriever
    extractor: FinancialExtractor
    extract_and_index_service: ExtractAndIndexSourceService
    messaging_update_source: MessagingUpdateSourcePort
    messaging_outbound: MessagingOutboundPort

    # Use cases
    approve_entry_uc: ApproveFinancialEntryUseCase
    correct_entry_uc: CorrectFinancialEntryUseCase
    discard_entry_uc: DiscardFinancialEntryUseCase
    get_report_uc: GetFinancialReportUseCase
    get_movement_evidence_url_uc: GetMovementEvidenceUrlUseCase
    manage_household_accounts_uc: ManageHouseholdAccountsUseCase
    manage_household_members_uc: ManageHouseholdMembersUseCase
    manage_telegram_channel_uc: ManageTelegramChannelUseCase
    handle_telegram_event_uc: HandleTelegramChannelEventUseCase
    ingest_telegram_message_uc: IngestTelegramMessageUseCase
    import_whatsapp_uc: ImportWhatsAppUseCase
    import_receipt_uc: ImportReceiptUseCase
    answer_question_uc: AnswerQuestionUseCase
    export_csv_uc: ExportMovementsCsvUseCase

    # Background worker
    telegram_polling_worker: TelegramPollingWorker
    telegram_polling_enabled: bool = False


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
    database_url: Optional[str] = None,
    supabase_url: Optional[str] = None,
    supabase_service_role_key: Optional[str] = None,
    storage_bucket: Optional[str] = None,
) -> AppContainer:
    """Builds and wires up the application dependency graph (Hexagonal composition root)."""
    configure_messaging_log_security()
    if not force_mock_ai:
        _load_backend_dotenv()

    # Database: PostgreSQL (Supabase) when DATABASE_URL is configured; SQLite for unit tests/explicit db_path
    if database_url and is_postgres_url(database_url):
        db = Database(database_url=database_url)
    elif db_path:
        db = Database(db_path=db_path)
    else:
        env_database_url = "" if force_mock_ai else os.getenv("DATABASE_URL", "").strip()
        if is_postgres_url(env_database_url):
            db = Database(database_url=env_database_url)
        else:
            default_sqlite = ":memory:" if force_mock_ai else os.getenv("DATABASE_PATH", "finance_family.db")
            db = Database(db_path=default_sqlite)
    db.create_tables()

    # File Storage: real Supabase Storage when SUPABASE_URL & SUPABASE_SERVICE_ROLE_KEY are set;
    # LocalStorageAdapter fallback for tests (explicit storage_dir) or environments without credentials.
    if storage_dir is not None:
        file_storage: FileStorage = LocalStorageAdapter(base_dir=storage_dir)
    else:
        resolved_sb_url = (
            supabase_url
            if supabase_url is not None
            else ("" if force_mock_ai else os.getenv("SUPABASE_URL", ""))
        ).strip()
        resolved_sb_key = (
            supabase_service_role_key
            if supabase_service_role_key is not None
            else ("" if force_mock_ai else os.getenv("SUPABASE_SERVICE_ROLE_KEY", ""))
        ).strip()
        resolved_bucket = (storage_bucket or os.getenv("STORAGE_BUCKET", "family-finance-files")).strip()
        if resolved_sb_url and resolved_sb_key:
            file_storage = SupabaseStorageAdapter(
                supabase_url=resolved_sb_url,
                service_role_key=resolved_sb_key,
                bucket_name=resolved_bucket,
            )
        else:
            upload_dir = os.getenv("UPLOAD_DIR", "uploads")
            file_storage = LocalStorageAdapter(base_dir=upload_dir)

    household_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_item_repo = SqlSourceItemRepository(db)
    financial_entry_repo = SqlFinancialEntryRepository(db)
    cursor_repo = SqlMessagingSyncCursorRepository(db)
    vector_repo = SqlVectorRepository(db)
    text_retriever = SqlTextRetriever(db)

    # Parser & OCR (SRP composite: PdfAndOcrTextExtractor delegates images to image OCR)
    parser = WhatsAppTxtParser()
    ocr_env = os.getenv("USE_MOCK_OCR")
    if force_mock_ai or (ocr_env is not None and ocr_env.lower() == "true"):
        base_image_ocr: ImageTextExtractor = MockImageTextExtractor()
    else:
        tesseract_extractor = TesseractImageTextExtractor()
        base_image_ocr = tesseract_extractor if tesseract_extractor.is_available() else MockImageTextExtractor()
    ocr_extractor: ImageTextExtractor = PdfAndOcrTextExtractor(image_ocr=base_image_ocr)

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
        raw_max_tokens = os.getenv("LLM_MAX_TOKENS", "1024").strip()
        try:
            llm_max_tokens = max(128, min(4096, int(raw_max_tokens)))
        except ValueError:
            llm_max_tokens = 1024
        llm_provider = ExternalLLMAdapter(
            api_key=llm_key,
            model=os.getenv("LLM_MODEL", default_model),
            base_url=os.getenv("LLM_BASE_URL", default_base),
            max_tokens=llm_max_tokens,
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
    extractor: FinancialExtractor = HybridFinancialExtractor(llm_provider=llm_provider)
    extract_and_index_service = ExtractAndIndexSourceService(
        financial_entry_repo=financial_entry_repo,
        extractor=extractor,
        chunker=chunker,
        vector_repo=vector_repo,
        embedding_provider=embedding_provider,
    )

    # Messaging gateway (Telegram Bot API when token configured & not force_mock_ai; Mock otherwise)
    telegram_bot_token = "" if force_mock_ai else os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    telegram_bot_username = os.getenv("TELEGRAM_BOT_USERNAME", "").strip() or None
    telegram_polling_flag = (
        not force_mock_ai
        and bool(telegram_bot_token)
        and os.getenv("TELEGRAM_POLLING_ENABLED", "false").strip().lower() == "true"
    )
    if telegram_bot_token:
        messaging_adapter: TelegramBotApiAdapter | MockMessagingGateway = TelegramBotApiAdapter(
            bot_token=telegram_bot_token
        )
    else:
        messaging_adapter = MockMessagingGateway()

    # Use Cases
    approve_entry_uc = ApproveFinancialEntryUseCase(household_repo, financial_entry_repo)
    correct_entry_uc = CorrectFinancialEntryUseCase(household_repo, financial_entry_repo)
    discard_entry_uc = DiscardFinancialEntryUseCase(household_repo, financial_entry_repo)
    get_report_uc = GetFinancialReportUseCase(household_repo, financial_entry_repo)
    get_movement_evidence_url_uc = GetMovementEvidenceUrlUseCase(
        household_repo=household_repo,
        financial_entry_repo=financial_entry_repo,
        file_storage=file_storage,
    )
    manage_household_accounts_uc = ManageHouseholdAccountsUseCase(household_repo=household_repo)
    manage_household_members_uc = ManageHouseholdMembersUseCase(household_repo=household_repo)
    manage_telegram_channel_uc = ManageTelegramChannelUseCase(
        household_repo=household_repo,
        bot_username=telegram_bot_username,
    )
    handle_telegram_event_uc = HandleTelegramChannelEventUseCase(
        household_repo=household_repo,
        outbound_port=messaging_adapter,
    )
    ingest_telegram_message_uc = IngestTelegramMessageUseCase(
        household_repo=household_repo,
        batch_repo=batch_repo,
        source_item_repo=source_item_repo,
        file_storage=file_storage,
        ocr_extractor=ocr_extractor,
        outbound_port=messaging_adapter,
        extract_and_index_service=extract_and_index_service,
    )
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
        extract_and_index_service=extract_and_index_service,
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
        extract_and_index_service=extract_and_index_service,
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

    telegram_polling_worker = TelegramPollingWorker(
        db=db,
        update_source=messaging_adapter,
        cursor_repo=cursor_repo,
        channel_event_uc=handle_telegram_event_uc,
        ingest_message_uc=ingest_telegram_message_uc,
    )

    return AppContainer(
        db=db,
        household_repo=household_repo,
        batch_repo=batch_repo,
        source_item_repo=source_item_repo,
        financial_entry_repo=financial_entry_repo,
        cursor_repo=cursor_repo,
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
        extract_and_index_service=extract_and_index_service,
        messaging_update_source=messaging_adapter,
        messaging_outbound=messaging_adapter,
        approve_entry_uc=approve_entry_uc,
        correct_entry_uc=correct_entry_uc,
        discard_entry_uc=discard_entry_uc,
        get_report_uc=get_report_uc,
        get_movement_evidence_url_uc=get_movement_evidence_url_uc,
        manage_household_accounts_uc=manage_household_accounts_uc,
        manage_household_members_uc=manage_household_members_uc,
        manage_telegram_channel_uc=manage_telegram_channel_uc,
        handle_telegram_event_uc=handle_telegram_event_uc,
        ingest_telegram_message_uc=ingest_telegram_message_uc,
        import_whatsapp_uc=import_whatsapp_uc,
        import_receipt_uc=import_receipt_uc,
        answer_question_uc=answer_question_uc,
        export_csv_uc=export_csv_uc,
        telegram_polling_worker=telegram_polling_worker,
        telegram_polling_enabled=telegram_polling_flag,
    )


def get_container() -> AppContainer:
    global _container
    if _container is None:
        _container = build_container()
    return _container


def set_container(container: AppContainer) -> None:
    global _container
    _container = container
