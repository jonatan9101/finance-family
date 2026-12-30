"""Unit tests for HandleTelegramChannelEventUseCase and IngestTelegramMessageUseCase."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
from pathlib import Path
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.ports.messaging_gateway import IncomingMessagingUpdate
from backend.app.application.services.document_chunker import DocumentChunker
from backend.app.application.services.extract_and_index_source_service import (
    ExtractAndIndexSourceService,
)
from backend.app.application.use_cases.channels.handle_telegram_channel_event_use_case import (
    HandleTelegramChannelEventUseCase,
    PAIRING_CONFIRMATION_MESSAGE,
    PairingRateLimiter,
)
from backend.app.application.use_cases.channels.ingest_telegram_message_use_case import (
    BoundedMediaGroupCaptionCache,
    IngestTelegramMessageUseCase,
)
from backend.app.application.use_cases.channels.manage_telegram_channel_use_case import (
    ManageTelegramChannelUseCase,
)
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import AccountType, MessagingProvider, ReviewStatus, SourceType
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.app.infrastructure.ai.retrieval.vector_repository import SqlVectorRepository
from backend.app.infrastructure.messaging.mock_messaging_gateway import MockMessagingGateway
from backend.app.infrastructure.ocr.pdf_and_ocr_extractor import PdfAndOcrTextExtractor
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_financial_entry_repository import SqlFinancialEntryRepository
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository
from backend.app.infrastructure.persistence.sql_import_batch_repository import SqlImportBatchRepository
from backend.app.infrastructure.persistence.sql_source_item_repository import SqlSourceItemRepository
from backend.app.infrastructure.storage.local_storage import LocalStorageAdapter
from backend.tests.async_helper import run_sync


class _ControlledImageOcr(ImageTextExtractor):
    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        return OCRResult(text=self.mapping.get(filename, ""), confidence=0.9, is_success=True)


def _build_env(tmp_path: Path, ocr_map: dict[str, str] | None = None):
    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    entry_repo = SqlFinancialEntryRepository(db)
    vector_repo = SqlVectorRepository(db)
    storage = LocalStorageAdapter(str(tmp_path / "uploads"))
    gateway = MockMessagingGateway()
    ocr = PdfAndOcrTextExtractor(_ControlledImageOcr(ocr_map or {}))
    extractor = HybridFinancialExtractor(llm_provider=MockLLMAdapter())
    chunker = DocumentChunker()
    embedder = MockEmbeddingAdapter(dimension=1536)
    pipe = ExtractAndIndexSourceService(
        financial_entry_repo=entry_repo,
        extractor=extractor,
        chunker=chunker,
        vector_repo=vector_repo,
        embedding_provider=embedder,
    )
    manage_uc = ManageTelegramChannelUseCase(hh_repo, bot_username="finanzas_bot")
    event_uc = HandleTelegramChannelEventUseCase(hh_repo, gateway, PairingRateLimiter())
    ingest_uc = IngestTelegramMessageUseCase(
        household_repo=hh_repo,
        batch_repo=batch_repo,
        source_item_repo=source_repo,
        file_storage=storage,
        ocr_extractor=ocr,
        outbound_port=gateway,
        extract_and_index_service=pipe,
        caption_cache=BoundedMediaGroupCaptionCache(),
    )
    return {
        "hh_repo": hh_repo,
        "batch_repo": batch_repo,
        "source_repo": source_repo,
        "entry_repo": entry_repo,
        "storage": storage,
        "gateway": gateway,
        "manage_uc": manage_uc,
        "event_uc": event_uc,
        "ingest_uc": ingest_uc,
    }


def _update(**kwargs) -> IncomingMessagingUpdate:
    defaults = dict(
        update_id=1,
        provider=MessagingProvider.TELEGRAM,
        chat_id="-1001001",
        chat_type="supergroup",
        chat_title="Familia",
        message_id=1,
        sender_name="Carlos",
        sent_at=datetime(2026, 12, 28, 14, 0, tzinfo=timezone.utc),
    )
    defaults.update(kwargs)
    return IncomingMessagingUpdate(**defaults)


def test_pairing_event_security_single_confirmation_rate_limit_and_migration(tmp_path: Path) -> None:
    env = _build_env(tmp_path)
    t0 = datetime(2026, 12, 28, 14, 0, tzinfo=timezone.utc)

    hh_a = Household.create(name="Hogar A", creator_user_id="admin-a")
    hh_b = Household.create(name="Hogar B", creator_user_id="admin-b")
    env["hh_repo"].save(hh_a)
    env["hh_repo"].save(hh_b)

    code_a = env["manage_uc"].generate_pairing_code(hh_a.id, "admin-a", now=t0).code
    code_b = env["manage_uc"].generate_pairing_code(hh_b.id, "admin-b", now=t0).code

    # Private chat rejected in silence
    r_priv = run_sync(
        env["event_uc"].execute(_update(chat_id="999", chat_type="private", text=f"/vincular {code_a}"), now=t0)
    )
    assert r_priv.action == "ignored"
    assert env["gateway"].sent_messages == []

    # Rate limit: 5 bad attempts block the 6th even with a valid code
    for i in range(5):
        r_bad = run_sync(
            env["event_uc"].execute(_update(update_id=10 + i, chat_id="-100999", text="/vincular FAM-BAD000"), now=t0)
        )
        assert r_bad.action == "ignored"
    r_limited = run_sync(
        env["event_uc"].execute(_update(update_id=20, chat_id="-100999", text=f"/vincular {code_a}"), now=t0)
    )
    assert r_limited.action == "ignored"
    assert r_limited.reason == "rate_limited"
    assert env["gateway"].sent_messages == []

    # Valid linking in group emits exactly ONE confirmation
    r_ok = run_sync(
        env["event_uc"].execute(_update(update_id=30, chat_id="-1001001", text=f"/vincular {code_a}"), now=t0)
    )
    assert r_ok.action == "linked"
    assert r_ok.household_id == hh_a.id
    assert env["gateway"].sent_messages == [("-1001001", PAIRING_CONFIRMATION_MESSAGE)]

    # Double-linking the same group to Household B is rejected in absolute silence
    r_double = run_sync(
        env["event_uc"].execute(_update(update_id=31, chat_id="-1001001", text=f"/vincular {code_b}"), now=t0)
    )
    assert r_double.action == "ignored"
    assert r_double.reason == "chat_already_linked"
    assert len(env["gateway"].sent_messages) == 1  # Still only the 1 original confirmation

    # Supergroup migration updates external_chat_id atomically
    r_mig = run_sync(
        env["event_uc"].execute(
            _update(update_id=32, chat_id="-1001001", migrate_to_chat_id="-100555666"),
            now=t0 + timedelta(minutes=1),
        )
    )
    assert r_mig.action == "migrated"
    found = env["hh_repo"].get_by_messaging_chat(MessagingProvider.TELEGRAM, "-100555666")
    assert found is not None and found.id == hh_a.id


def test_ingest_text_photo_non_bank_caption_album_and_3_layer_dedup_zero_orphans(tmp_path: Path) -> None:
    env = _build_env(
        tmp_path,
        ocr_map={
            "breb1.jpg": "Transferencia exitosa BreB\nComprobante No. 00049218\nTotal pagado: $120.000",
            "breb_recompressed.jpg": "Transferencia exitosa BreB\nComprobante No. 00049218\nTotal pagado: $120.000",
            "bolsas.jpg": "",
            "album_1.jpg": "Transferencia exitosa Bancolombia\nComprobante No. 11122233\nTotal pagado: $50.000",
            "album_2.jpg": "Transferencia exitosa Bancolombia\nComprobante No. 44455566\nTotal pagado: $70.000",
        },
    )
    t0 = datetime(2026, 12, 28, 15, 0, tzinfo=timezone.utc)
    hh = Household.create(name="Familia", creator_user_id="admin-1")
    acc_banco = hh.add_account(name="Bancolombia 7880", account_type=AccountType.SAVINGS, institution="Bancolombia", last4="7880")
    acc_cash = hh.add_account(name="Efectivo", account_type=AccountType.CASH)
    env["hh_repo"].save(hh)

    code = env["manage_uc"].generate_pairing_code(hh.id, "admin-1", now=t0).code
    run_sync(env["event_uc"].execute(_update(update_id=1, text=f"/vincular {code}"), now=t0))

    # 1. Trivial greeting discarded completely
    r_hi = run_sync(env["ingest_uc"].execute(_update(update_id=2, message_id=2, text="Buenos días a todos")))
    assert r_hi.status == "ignored"

    # 2. Financial text message creates Pending candidate + daily batch without chat_id
    r_txt = run_sync(
        env["ingest_uc"].execute(
            _update(update_id=3, message_id=3, text="Pagué 64.500 en Farmatodo desde cuenta 7880")
        )
    )
    assert r_txt.status == "processed"
    assert r_txt.candidate_created is True
    batches = env["batch_repo"].list_by_household(hh.id)
    assert len(batches) == 1
    assert batches[0].original_filename == "Grupo de Telegram · 2026-12-28"
    assert "-1001001" not in batches[0].original_filename

    # 3. Receipt photo + caption + 3-layer deduplication (same voucher code recompressed = 0 orphan files!)
    jpeg1 = b"\xff\xd8\xff\xe0receipt-one"
    jpeg_recomp = b"\xff\xd8\xff\xe0receipt-one-recompressed-different-hash"
    env["gateway"].register_file("f_breb1", jpeg1, "breb1.jpg")
    env["gateway"].register_file("f_breb2", jpeg_recomp, "breb_recompressed.jpg")

    r_img1 = run_sync(
        env["ingest_uc"].execute(
            _update(
                update_id=4,
                message_id=4,
                attachment_file_id="f_breb1",
                attachment_mime_type="image/jpeg",
                attachment_file_name="breb1.jpg",
                caption="Mercado semanal cuenta 7880",
            )
        )
    )
    assert r_img1.status == "processed" and r_img1.candidate_created is True
    uploads_dir = tmp_path / "uploads" / hh.id / "receipts"
    assert len(list(uploads_dir.iterdir())) == 1

    # Duplicate by external_message_id (Layer 1)
    r_dup1 = run_sync(
        env["ingest_uc"].execute(
            _update(update_id=4, message_id=4, attachment_file_id="f_breb1", attachment_file_name="breb1.jpg")
        )
    )
    assert r_dup1.status == "duplicate_skipped"
    assert len(list(uploads_dir.iterdir())) == 1

    # Duplicate by SHA-256 (Layer 2)
    r_dup2 = run_sync(
        env["ingest_uc"].execute(
            _update(update_id=5, message_id=5, attachment_file_id="f_breb1", attachment_file_name="breb1.jpg")
        )
    )
    assert r_dup2.status == "duplicate_skipped"
    assert len(list(uploads_dir.iterdir())) == 1

    # Duplicate by Comprobante No. 00049218 despite different binary hash (Layer 3 -> ZERO orphan files!)
    r_dup3 = run_sync(
        env["ingest_uc"].execute(
            _update(
                update_id=6,
                message_id=6,
                attachment_file_id="f_breb2",
                attachment_mime_type="image/jpeg",
                attachment_file_name="breb_recompressed.jpg",
            )
        )
    )
    assert r_dup3.status == "duplicate_skipped"
    assert r_dup3.reason == "duplicate_voucher_code"
    assert len(list(uploads_dir.iterdir())) == 1  # Zero orphan files!

    # 4. Non-banking photo with financial caption (RF-05)
    env["gateway"].register_file("f_bolsas", b"\xff\xd8\xff\xe0groceries-photo", "bolsas.jpg")
    r_nonbank = run_sync(
        env["ingest_uc"].execute(
            _update(
                update_id=7,
                message_id=7,
                attachment_file_id="f_bolsas",
                attachment_mime_type="image/jpeg",
                attachment_file_name="bolsas.jpg",
                caption="Compré frutas por 45.000 en efectivo",
            )
        )
    )
    assert r_nonbank.status == "processed" and r_nonbank.candidate_created is True
    nonbank_entry = env["entry_repo"].get_by_id(hh.id, r_nonbank.candidate_id)
    assert nonbank_entry is not None
    assert nonbank_entry.amount.amount == Decimal("45000")
    assert nonbank_entry.account_id == acc_cash.id
    assert nonbank_entry.review_status == ReviewStatus.PENDING

    # 5. Album (media_group_id) sharing caption even when 2nd photo arrives after cache clear (DB fallback!)
    env["gateway"].register_file("f_alb1", b"\xff\xd8\xff\xe0alb-1", "album_1.jpg")
    env["gateway"].register_file("f_alb2", b"\xff\xd8\xff\xe0alb-2", "album_2.jpg")
    r_alb1 = run_sync(
        env["ingest_uc"].execute(
            _update(
                update_id=8,
                message_id=8,
                media_group_id="mg-42",
                attachment_file_id="f_alb1",
                attachment_mime_type="image/jpeg",
                attachment_file_name="album_1.jpg",
                caption="Pagos servicios cuenta 7880",
            )
        )
    )
    assert r_alb1.status == "processed" and r_alb1.candidate_created is True
    # Simulate process restart by clearing in-memory caption cache
    env["ingest_uc"].caption_cache = BoundedMediaGroupCaptionCache()
    r_alb2 = run_sync(
        env["ingest_uc"].execute(
            _update(
                update_id=9,
                message_id=9,
                media_group_id="mg-42",
                attachment_file_id="f_alb2",
                attachment_mime_type="image/jpeg",
                attachment_file_name="album_2.jpg",
                caption=None,
            )
        )
    )
    assert r_alb2.status == "processed" and r_alb2.candidate_created is True
    alb2_entry = env["entry_repo"].get_by_id(hh.id, r_alb2.candidate_id)
    assert alb2_entry is not None
    assert alb2_entry.account_id == acc_banco.id

    # 6. Paused channel discards incoming messages completely
    env["manage_uc"].pause(hh.id, "admin-1")
    r_paused = run_sync(
        env["ingest_uc"].execute(_update(update_id=10, message_id=10, text="Pagué 30.000 de taxi"))
    )
    assert r_paused.status == "ignored"
    assert r_paused.reason == "channel_paused_or_inactive"
    # Silence maintained throughout ingestion (still only 1 pairing confirmation)
    assert len(env["gateway"].sent_messages) == 1


def test_transient_failures_in_llm_and_embeddings_are_resumable_without_losing_messages_or_files(
    tmp_path: Path,
) -> None:
    import pytest
    from backend.app.application.ports.llm_provider import LLMProvider, LLMResponse
    from backend.app.domain.shared.enums import ProcessingStatus
    from backend.app.infrastructure.ai.exceptions import EmbeddingException, LLMRateLimitException
    from backend.app.infrastructure.messaging.telegram_polling_worker import TelegramPollingWorker
    from backend.app.infrastructure.persistence.sql_messaging_sync_cursor_repository import (
        SqlMessagingSyncCursorRepository,
    )

    class _FlakyLLM(LLMProvider):
        def __init__(self) -> None:
            self.calls = 0
            self.fail_next = False
            self._delegate = MockLLMAdapter()

        async def generate(self, prompt: str, **kwargs) -> LLMResponse:
            self.calls += 1
            if self.fail_next:
                self.fail_next = False
                raise LLMRateLimitException("429 simulated transient quota")
            return await self._delegate.generate(prompt, **kwargs)

    class _FlakyEmbedder(MockEmbeddingAdapter):
        def __init__(self) -> None:
            super().__init__(dimension=1536)
            self.calls = 0
            self.fail_next = False

        async def embed(self, texts: list[str]) -> list[list[float]]:
            self.calls += 1
            if self.fail_next:
                self.fail_next = False
                raise EmbeddingException("503 simulated transient embedding failure")
            return await super().embed(texts)

    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    batch_repo = SqlImportBatchRepository(db)
    source_repo = SqlSourceItemRepository(db)
    entry_repo = SqlFinancialEntryRepository(db)
    vector_repo = SqlVectorRepository(db)
    cursor_repo = SqlMessagingSyncCursorRepository(db)
    storage = LocalStorageAdapter(str(tmp_path / "uploads_retry"))
    gateway = MockMessagingGateway()
    ocr = PdfAndOcrTextExtractor(
        _ControlledImageOcr(
            {
                "recibo_retry.jpg": "Transferencia exitosa Bancolombia\nComprobante No. 98765432\nTotal pagado: $85.000",
            }
        )
    )
    flaky_llm = _FlakyLLM()
    flaky_embedder = _FlakyEmbedder()
    pipe = ExtractAndIndexSourceService(
        financial_entry_repo=entry_repo,
        extractor=HybridFinancialExtractor(llm_provider=flaky_llm),
        chunker=DocumentChunker(),
        vector_repo=vector_repo,
        embedding_provider=flaky_embedder,
    )
    manage_uc = ManageTelegramChannelUseCase(hh_repo, bot_username="finanzas_bot")
    event_uc = HandleTelegramChannelEventUseCase(hh_repo, gateway, PairingRateLimiter())
    ingest_uc = IngestTelegramMessageUseCase(
        household_repo=hh_repo,
        batch_repo=batch_repo,
        source_item_repo=source_repo,
        file_storage=storage,
        ocr_extractor=ocr,
        outbound_port=gateway,
        extract_and_index_service=pipe,
    )
    worker = TelegramPollingWorker(
        db=db,
        update_source=gateway,
        cursor_repo=cursor_repo,
        channel_event_uc=event_uc,
        ingest_message_uc=ingest_uc,
    )

    t0 = datetime(2026, 12, 28, 16, 0, tzinfo=timezone.utc)
    hh = Household.create(name="Hogar Resiliente", creator_user_id="admin-r")
    hh_repo.save(hh)
    code = manage_uc.generate_pairing_code(hh.id, "admin-r", now=t0).code
    run_sync(event_uc.execute(_update(update_id=1, text=f"/vincular {code}"), now=t0))

    # --- Scenario A: Text message hits transient 429 LLM on 1st attempt, followed by msg 102 ---
    # Use phrasing that passes pre-qualification to invoke LLM rather than high-confidence rules
    msg_101 = _update(
        update_id=101,
        message_id=101,
        text="Ayer en el mercado del barrio dejamos 38 mil pesos en verduras",
        sent_at=t0,
    )
    msg_102 = _update(
        update_id=102,
        message_id=102,
        text="Acordamos revisar el presupuesto familiar del mes el domingo",
        sent_at=t0,
    )
    gateway.enqueue_update(msg_101)
    gateway.enqueue_update(msg_102)
    flaky_llm.fail_next = True

    with pytest.raises(LLMRateLimitException):
        run_sync(worker.poll_once())

    # Cursor MUST NOT advance; SourceItem 101 must be FAILED (not PROCESSED), 0 entries, 0 chunks
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) is None
    si_101_failed = source_repo.find_by_external_message_id(hh.id, "telegram:-1001001:101")
    assert si_101_failed is not None
    assert si_101_failed.processing_status == ProcessingStatus.FAILED
    assert entry_repo.list_entries(hh.id) == []

    # Retry poll_once: Layer 1 must NOT skip FAILED item; LLM succeeds on 2nd call and cursor reaches 102
    advanced = run_sync(worker.poll_once())
    assert advanced == 2
    assert flaky_llm.calls == 2
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 102
    si_101_ok = source_repo.find_by_external_message_id(hh.id, "telegram:-1001001:101")
    assert si_101_ok is not None and si_101_ok.processing_status == ProcessingStatus.PROCESSED
    batches = batch_repo.list_by_household(hh.id)
    assert len(batches) == 1
    assert batches[0].total_items == 2
    assert batches[0].processed_items == 2

    # --- Scenario B / P1: Attachment hits transient EmbeddingException after upload & SourceItem save ---
    gateway.register_file("f_retry", b"\xff\xd8\xff\xe0receipt-retry-bytes", "recibo_retry.jpg")
    msg_200 = _update(
        update_id=200,
        message_id=200,
        attachment_file_id="f_retry",
        attachment_mime_type="image/jpeg",
        attachment_file_name="recibo_retry.jpg",
        caption="Pago servicios",
        sent_at=t0,
    )
    gateway.enqueue_update(msg_200)
    flaky_embedder.fail_next = True
    embed_calls_before = flaky_embedder.calls

    with pytest.raises(EmbeddingException):
        run_sync(worker.poll_once())

    # Cursor stays at 102; no partial FinancialEntry written; SourceItem is FAILED and Storage file still exists!
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 102
    si_200_failed = source_repo.find_by_external_message_id(hh.id, "telegram:-1001001:200")
    assert si_200_failed is not None
    assert si_200_failed.processing_status == ProcessingStatus.FAILED
    assert si_200_failed.storage_path is not None
    assert len(storage.get_file(si_200_failed.storage_path)) > 0
    assert entry_repo.find_by_source_item_id(hh.id, si_200_failed.id) is None
    uploads_dir = tmp_path / "uploads_retry" / hh.id / "receipts"
    assert len(list(uploads_dir.iterdir())) == 1

    # Retry poll_once: reprocesses msg 200 idempotently reusing existing file, creates candidate + chunks, advances cursor to 200
    advanced_2 = run_sync(worker.poll_once())
    assert advanced_2 == 1
    assert flaky_embedder.calls == embed_calls_before + 2
    assert cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 200
    si_200_ok = source_repo.find_by_external_message_id(hh.id, "telegram:-1001001:200")
    assert si_200_ok is not None and si_200_ok.processing_status == ProcessingStatus.PROCESSED
    assert len(list(uploads_dir.iterdir())) == 1  # Reused file, zero duplicate objects!
    entry_200 = entry_repo.find_by_source_item_id(hh.id, si_200_ok.id)
    assert entry_200 is not None
    assert entry_200.amount.amount == Decimal("85000")

    # Subsequent duplicate delivery of msg 200 is now skipped by Layer 1
    dup_res = run_sync(ingest_uc.execute(msg_200))
    assert dup_res.status == "duplicate_skipped"
    assert dup_res.reason == "duplicate_external_message_id"
