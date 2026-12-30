"""Unit tests for unified AI/extractor/worker error classification (A3 & A4)."""

import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import json
import logging
from typing import Any, Dict, Optional
import httpx
import pytest
from backend.app.application.ports.ai_exceptions import (
    EmbeddingClientErrorException,
    EmbeddingDimensionMismatchException,
    EmbeddingException,
    LLMAuthenticationException,
    LLMClientErrorException,
    LLMException,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMValidationException,
)
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.ports.llm_provider import LLMProvider, LLMResponse
from backend.app.application.ports.messaging_gateway import (
    IncomingMessagingUpdate,
    InvalidMessagingMediaException,
    TransientMessagingError,
)
from backend.app.application.services.document_chunker import DocumentChunker
from backend.app.application.services.extract_and_index_source_service import (
    ExtractAndIndexSourceService,
)
from backend.app.application.use_cases.channels.handle_telegram_channel_event_use_case import (
    HandleTelegramChannelEventUseCase,
    PairingRateLimiter,
)
from backend.app.application.use_cases.channels.ingest_telegram_message_use_case import (
    IngestTelegramMessageUseCase,
)
from backend.app.application.use_cases.channels.manage_telegram_channel_use_case import (
    ManageTelegramChannelUseCase,
)
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import (
    ImportStatus,
    MessagingProvider,
    ProcessingStatus,
    SourceType,
)
from backend.app.domain.shared.exceptions import (
    InvalidCategoryException,
    InvalidCurrencyException,
    InvalidTransactionDateException,
)
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.llm.external_llm import ExternalLLMAdapter
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.messaging.mock_messaging_gateway import MockMessagingGateway
from backend.app.infrastructure.messaging.telegram_polling_worker import (
    TelegramPollingWorker,
    _is_configuration_error,
    _is_transient_error,
)
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import (
    SqlFinancialEntryRepository,
)
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import (
    SqlImportBatchRepository,
)
from backend.app.infrastructure.persistence.sql_messaging_sync_cursor_repository import (
    SqlMessagingSyncCursorRepository,
)
from backend.app.infrastructure.persistence.sql_source_item_repository import (
    SqlSourceItemRepository,
)
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter
from backend.tests.async_helper import run_sync


class _NoopOcr(ImageTextExtractor):
    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        return OCRResult(text="", confidence=0.0, is_success=False)


class _RawOutputLLM(LLMProvider):
    def __init__(self, raw_content: str) -> None:
        self.raw_content = raw_content
        self.calls = 0

    async def generate(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        response_schema: Optional[Dict[str, Any]] = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        self.calls += 1
        return LLMResponse(content=self.raw_content, model="raw-mock")


class _ExceptionLLM(LLMProvider):
    def __init__(self, exc: Exception) -> None:
        self.exc = exc
        self.calls = 0

    async def generate(self, prompt: str, **kwargs) -> LLMResponse:
        self.calls += 1
        raise self.exc


def test_is_transient_error_classifies_ai_and_domain_subtypes_accurately() -> None:
    # Transient (safe to retry)
    assert _is_transient_error(LLMRateLimitException("429")) is True
    assert _is_transient_error(LLMTimeoutException("timeout")) is True
    assert _is_transient_error(LLMException("502 upstream")) is True
    assert _is_transient_error(EmbeddingException("503 upstream")) is True
    assert _is_transient_error(TransientMessagingError("net")) is True

    # Non-transient AI & configuration errors (MUST NOT be classified as transient!)
    assert _is_transient_error(LLMAuthenticationException("401")) is False
    assert _is_transient_error(LLMValidationException("bad json")) is False
    assert _is_transient_error(LLMClientErrorException("400")) is False
    assert _is_transient_error(EmbeddingDimensionMismatchException("dim 768 != 1536")) is False
    assert _is_transient_error(EmbeddingClientErrorException("400")) is False

    # Configuration-fatal identification
    assert _is_configuration_error(LLMAuthenticationException("401")) is True
    assert _is_configuration_error(EmbeddingDimensionMismatchException("dim")) is True
    assert _is_configuration_error(LLMValidationException("bad json")) is False

    # Domain & media permanent errors
    assert _is_transient_error(InvalidMessagingMediaException("corrupt")) is False
    assert _is_transient_error(InvalidCurrencyException("GBP")) is False
    assert _is_transient_error(InvalidTransactionDateException("ayer")) is False
    assert _is_transient_error(InvalidCategoryException("X")) is False


def test_extractor_gracefully_normalizes_relative_date_and_short_category_and_logs_invalid_currency(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # 1. Relative date ('ayer') and 1-char category ('X') degrade safely to fallback date and 'Sin Categoría'
    payload_recoverable = json.dumps(
        {
            "has_movement": True,
            "movement_type": "expense",
            "amount": 38000,
            "currency": "$",
            "transaction_date": "ayer",
            "description": "Verduras barrio",
            "category_suggestion": "X",
            "evidence_text": "38 mil en verduras",
            "event_status": "completed",
            "confidence": 0.91,
        }
    )
    ext_ok = HybridFinancialExtractor(llm_provider=_RawOutputLLM(payload_recoverable))
    si = SourceItem(
        id="si-rec-1",
        household_id="hh-1",
        import_batch_id="b-1",
        source_type=SourceType.TELEGRAM_TEXT,
        original_text="En el mercado dejamos 38 mil pesos en verduras",
        occurred_at=datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc),
    )
    candidate = run_sync(ext_ok.extract_candidate(si))
    assert candidate is not None
    assert candidate.amount.amount == Decimal("38000")
    assert candidate.amount.currency.code == "COP"
    assert candidate.transaction_date.to_iso() == "2026-12-28"
    assert candidate.category.name == "Sin Categoría"

    # 2. Unsupported currency ('GBP') or non-JSON logs warning (without raw PII) and raises LLMValidationException
    secret_text = "En el mercado dejamos 38 mil pesos secreto_privado_991"
    bad_currency_json = json.dumps(
        {
            "has_movement": True,
            "movement_type": "expense",
            "amount": 38000,
            "currency": "GBP",
            "event_status": "completed",
        }
    )
    ext_bad = HybridFinancialExtractor(llm_provider=_RawOutputLLM(bad_currency_json))
    si_bad = SourceItem(
        id="si-bad-1",
        household_id="hh-1",
        import_batch_id="b-1",
        source_type=SourceType.TELEGRAM_TEXT,
        original_text=secret_text,
    )
    with caplog.at_level(logging.WARNING):
        with pytest.raises(LLMValidationException):
            run_sync(ext_bad.extract_candidate(si_bad))

    assert "Invalid LLM extraction output" in caplog.text
    assert "si-bad-1" in caplog.text
    assert "secreto_privado_991" not in caplog.text


def test_worker_isolates_llm_validation_error_with_failed_item_and_stops_bounded_on_bad_auth(
    tmp_path,
) -> None:
    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    entry_repo = SqlFinancialEntryRepository(db)
    vector_repo = SqlVectorRepository(db)
    cursor_repo = SqlMessagingSyncCursorRepository(db)
    storage = LocalStorageAdapter(str(tmp_path / "uploads"))
    gateway = MockMessagingGateway()

    bad_json_llm = _RawOutputLLM(
        json.dumps(
            {
                "has_movement": True,
                "movement_type": "expense",
                "amount": 38000,
                "currency": "GBP",
                "event_status": "completed",
            }
        )
    )
    pipe = ExtractAndIndexSourceService(
        financial_entry_repo=entry_repo,
        extractor=HybridFinancialExtractor(llm_provider=bad_json_llm),
        chunker=DocumentChunker(),
        vector_repo=vector_repo,
        embedding_provider=MockEmbeddingAdapter(dimension=1536),
    )
    manage_uc = ManageTelegramChannelUseCase(hh_repo)
    event_uc = HandleTelegramChannelEventUseCase(hh_repo, gateway, PairingRateLimiter())
    ingest_uc = IngestTelegramMessageUseCase(
        household_repo=hh_repo,
        batch_repo=batch_repo,
        source_item_repo=source_repo,
        file_storage=storage,
        ocr_extractor=_NoopOcr(),
        outbound_port=gateway,
        extract_and_index_service=pipe,
    )
    worker = TelegramPollingWorker(
        db=db,
        update_source=gateway,
        cursor_repo=cursor_repo,
        channel_event_uc=event_uc,
        ingest_message_uc=ingest_uc,
        base_backoff_seconds=0.001,
        max_backoff_seconds=0.002,
        max_config_failures=2,
    )

    t0 = datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc)
    hh = Household.create(name="Familia", creator_user_id="admin-1")
    hh_repo.save(hh)
    code = manage_uc.generate_pairing_code(hh.id, "admin-1", now=t0).code
    run_sync(
        event_uc.execute(
            IncomingMessagingUpdate(
                update_id=1,
                provider=MessagingProvider.TELEGRAM,
                chat_id="-100500",
                chat_type="supergroup",
                chat_title="Familia",
                message_id=1,
                sender_name="Ana",
                sent_at=t0,
                text=f"/vincular {code}",
            ),
            now=t0,
        )
    )

    # 1. LLMValidationException on update_id=300: SourceItem marked FAILED (not PROCESSED),
    # daily batch records COMPLETED_WITH_WARNINGS, cursor advances to 300 without freezing bot!
    gateway.enqueue_update(
        IncomingMessagingUpdate(
            update_id=300,
            provider=MessagingProvider.TELEGRAM,
            chat_id="-100500",
            chat_type="supergroup",
            chat_title="Familia",
            message_id=300,
            sender_name="Ana",
            sent_at=t0,
            text="Ayer en el mercado del barrio dejamos 38 mil pesos en verduras",
        )
    )
    advanced = run_sync(worker.poll_once())
    assert advanced == 1
    assert worker.poison_pill_count == 1
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 300

    si_300 = source_repo.find_by_external_message_id(hh.id, "telegram:-100500:300")
    assert si_300 is not None
    assert si_300.processing_status == ProcessingStatus.FAILED
    batches = batch_repo.list_by_household(hh.id)
    assert len(batches) == 1
    assert batches[0].status == ImportStatus.COMPLETED_WITH_WARNINGS
    assert batches[0].error_summary is not None

    # 2. LLMAuthenticationException (401 bad API key) on update_id=301:
    # MUST NOT advance cursor (remains 300) AND run_loop MUST stop after max_config_failures=2 (no infinite loop!)
    auth_fail_llm = _ExceptionLLM(LLMAuthenticationException("Invalid LLM API Key."))
    pipe.extractor = HybridFinancialExtractor(llm_provider=auth_fail_llm)
    gateway.enqueue_update(
        IncomingMessagingUpdate(
            update_id=301,
            provider=MessagingProvider.TELEGRAM,
            chat_id="-100500",
            chat_type="supergroup",
            chat_title="Familia",
            message_id=301,
            sender_name="Ana",
            sent_at=t0,
            text="En la tienda dejamos 25 mil pesos de pan",
        )
    )

    asyncio.run(worker.run_loop())
    assert auth_fail_llm.calls == 2
    assert worker.is_degraded is True
    assert worker.degraded_reason == "LLMAuthenticationException"
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 300


def test_external_llm_adapter_sanitizes_invalid_json_and_separates_4xx_error() -> None:
    def bad_json_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "NO ES JSON DATO_SENSIBLE_CHAT_123"}}]},
        )

    async def _call_bad_json():
        async with httpx.AsyncClient(transport=httpx.MockTransport(bad_json_handler)) as client:
            adapter = ExternalLLMAdapter(api_key="k", client=client)
            await adapter.generate("prompt", response_schema={"type": "object"})

    with pytest.raises(LLMValidationException) as exc_info:
        run_sync(_call_bad_json())
    assert "DATO_SENSIBLE_CHAT_123" not in str(exc_info.value)

    def client_400_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="Bad request raw body")

    async def _call_400():
        async with httpx.AsyncClient(transport=httpx.MockTransport(client_400_handler)) as client:
            adapter = ExternalLLMAdapter(api_key="k", max_retries=2, client=client)
            await adapter.generate("prompt")

    with pytest.raises(LLMClientErrorException) as exc_400:
        run_sync(_call_400())
    assert "Bad request raw body" not in str(exc_400.value)
