import asyncio
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import logging
import os
from typing import Optional, Tuple
from backend.app.application.ports.ai_exceptions import (
    EmbeddingClientErrorException,
    LLMClientErrorException,
    LLMValidationException,
)
from backend.app.application.ports.file_storage import FileStorage
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.ports.messaging_gateway import (
    IncomingMessagingUpdate,
    InvalidMessagingMediaException,
    MessagingOutboundPort,
)
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.application.services.extract_and_index_source_service import (
    ExtractAndIndexSourceService,
    extract_voucher_code,
)
from backend.app.application.use_cases.channels.substantive_filter import is_substantive_message
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import MessagingProvider, ProcessingStatus, SourceType
from backend.app.domain.shared.exceptions import DomainException
from backend.app.domain.source_item.source_item import SourceItem


logger = logging.getLogger(__name__)

MAX_TELEGRAM_FILE_BYTES = 10 * 1024 * 1024  # 10 MB
SUPPORTED_ATTACHMENT_MIMES = frozenset(
    {"image/jpeg", "image/jpg", "image/png", "image/webp", "application/pdf"}
)

_MIME_TO_CANONICAL_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}

_COMPATIBLE_EXTS_BY_MIME = {
    "image/jpeg": (".jpg", ".jpeg"),
    "image/jpg": (".jpg", ".jpeg"),
    "image/png": (".png",),
    "image/webp": (".webp",),
    "application/pdf": (".pdf",),
}


def canonicalize_filename_for_mime(raw_filename: Optional[str], mime_type: str) -> str:
    """Derives a safe storage filename whose extension strictly matches the validated binary MIME type."""
    normalized_mime = (mime_type or "").lower().strip()
    canonical_ext = _MIME_TO_CANONICAL_EXT.get(normalized_mime, ".bin")
    allowed_exts = _COMPATIBLE_EXTS_BY_MIME.get(normalized_mime, (canonical_ext,))

    base_raw = os.path.basename((raw_filename or "").replace("\\", "/")).strip()
    if not base_raw:
        return f"comprobante{canonical_ext}"

    stem, ext = os.path.splitext(base_raw)
    clean_stem = stem.strip() or "comprobante"
    if ext.lower() in allowed_exts:
        return f"{clean_stem}{ext.lower()}"
    return f"{clean_stem}{canonical_ext}"


async def _extract_text_non_blocking(
    extractor: ImageTextExtractor, file_bytes: bytes, filename: str
) -> OCRResult:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return extractor.extract_text(file_bytes, filename)
    return await asyncio.to_thread(extractor.extract_text, file_bytes, filename)


class BoundedMediaGroupCaptionCache:
    """Bounded TTL cache (max 200 entries, TTL 120s) for sharing captions across Telegram album photos."""

    def __init__(self, max_entries: int = 200, ttl_seconds: int = 120) -> None:
        self.max_entries = max_entries
        self.ttl = timedelta(seconds=ttl_seconds)
        self._store: OrderedDict[Tuple[str, str], Tuple[str, datetime]] = OrderedDict()

    def set(self, chat_id: str, media_group_id: str, caption: str, now: Optional[datetime] = None) -> None:
        cleaned = (caption or "").strip()
        if not cleaned or not media_group_id:
            return
        current = now or datetime.now(timezone.utc)
        key = (chat_id, media_group_id)
        self._store[key] = (cleaned, current)
        self._store.move_to_end(key)
        while len(self._store) > self.max_entries:
            self._store.popitem(last=False)

    def get(self, chat_id: str, media_group_id: str, now: Optional[datetime] = None) -> Optional[str]:
        if not media_group_id:
            return None
        key = (chat_id, media_group_id)
        entry = self._store.get(key)
        if not entry:
            return None
        caption, stored_at = entry
        current = now or datetime.now(timezone.utc)
        if current - stored_at > self.ttl:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return caption


@dataclass(frozen=True)
class TelegramIngestResult:
    status: str  # "processed" | "ignored" | "duplicate_skipped" | "invalid_media"
    household_id: Optional[str] = None
    source_item_id: Optional[str] = None
    candidate_created: bool = False
    candidate_id: Optional[str] = None
    reason: Optional[str] = None


class IngestTelegramMessageUseCase:
    """Cohesive use case for passive read-only ingestion of Telegram text, photos, albums, and PDFs.

    Depends exclusively on MessagingOutboundPort (ISP), repositories, FileStorage, ImageTextExtractor,
    and ExtractAndIndexSourceService (DRY).
    """

    def __init__(
        self,
        household_repo: HouseholdRepository,
        batch_repo: ImportBatchRepository,
        source_item_repo: SourceItemRepository,
        file_storage: FileStorage,
        ocr_extractor: ImageTextExtractor,
        outbound_port: MessagingOutboundPort,
        extract_and_index_service: ExtractAndIndexSourceService,
        caption_cache: Optional[BoundedMediaGroupCaptionCache] = None,
    ) -> None:
        self.household_repo = household_repo
        self.batch_repo = batch_repo
        self.source_item_repo = source_item_repo
        self.file_storage = file_storage
        self.ocr_extractor = ocr_extractor
        self.outbound_port = outbound_port
        self.extract_and_index_service = extract_and_index_service
        self.caption_cache = caption_cache or BoundedMediaGroupCaptionCache()

    async def execute(
        self,
        update: IncomingMessagingUpdate,
        *,
        shared_caption: Optional[str] = None,
    ) -> TelegramIngestResult:
        # 1. Tenant lookup & active listening check (unlinked/paused discarded immediately in memory)
        household = self.household_repo.get_by_messaging_chat(
            MessagingProvider.TELEGRAM, update.chat_id
        )
        if household is None:
            return TelegramIngestResult(status="ignored", reason="unlinked_group")

        channel = household.get_messaging_channel(MessagingProvider.TELEGRAM)
        if channel is None or not channel.is_listening():
            return TelegramIngestResult(
                status="ignored",
                household_id=household.id,
                reason="channel_paused_or_inactive",
            )

        # 2. Discard unsupported media (stickers, audio, voice, video, polls, contacts, etc.)
        if update.is_unsupported_media and not update.attachment_file_id:
            return TelegramIngestResult(
                status="ignored",
                household_id=household.id,
                reason="unsupported_media",
            )

        # 3. Deduplication Layer 1: external_message_id within household (resumable if PENDING/FAILED)
        ext_msg_id = f"telegram:{update.chat_id}:{update.message_id}"
        existing_by_ext = self.source_item_repo.find_by_external_message_id(household.id, ext_msg_id)
        if existing_by_ext is not None and existing_by_ext.processing_status == ProcessingStatus.PROCESSED:
            logger.info(
                "Skipped duplicate Telegram message by external_message_id household_id=%s update_id=%s",
                household.id,
                update.update_id,
            )
            return TelegramIngestResult(
                status="duplicate_skipped",
                household_id=household.id,
                reason="duplicate_external_message_id",
            )

        if update.attachment_file_id:
            return await self._ingest_attachment(
                household=household,
                update=update,
                ext_msg_id=ext_msg_id,
                shared_caption=shared_caption,
                existing_item=existing_by_ext,
            )

        return await self._ingest_text(
            household=household,
            update=update,
            ext_msg_id=ext_msg_id,
            existing_item=existing_by_ext,
        )

    async def _ingest_attachment(
        self,
        *,
        household,
        update: IncomingMessagingUpdate,
        ext_msg_id: str,
        shared_caption: Optional[str],
        existing_item: Optional[SourceItem] = None,
    ) -> TelegramIngestResult:
        # Resolve effective caption across album (update -> batch pre-scan -> memory cache -> DB fallback)
        effective_caption = (update.caption or shared_caption or "").strip()
        if update.media_group_id:
            if effective_caption:
                self.caption_cache.set(update.chat_id, update.media_group_id, effective_caption)
            else:
                cached = self.caption_cache.get(update.chat_id, update.media_group_id)
                if cached:
                    effective_caption = cached
                else:
                    db_caption = self.source_item_repo.find_recent_caption_by_media_group(
                        household.id, update.media_group_id
                    )
                    if db_caption:
                        effective_caption = db_caption
                        self.caption_cache.set(update.chat_id, update.media_group_id, db_caption)

        # Pre-check declared attachment limits before download
        if update.attachment_size_bytes is not None and update.attachment_size_bytes > MAX_TELEGRAM_FILE_BYTES:
            logger.warning(
                "Skipped oversized Telegram attachment household_id=%s update_id=%s",
                household.id,
                update.update_id,
            )
            self._record_daily_batch_warning(
                household.id, update.sent_at, "Archivo omitido por superar el tamaño máximo permitido."
            )
            return TelegramIngestResult(
                status="invalid_media",
                household_id=household.id,
                reason="file_too_large",
            )

        if (
            update.attachment_mime_type
            and update.attachment_mime_type.lower() not in SUPPORTED_ATTACHMENT_MIMES
        ):
            logger.warning(
                "Skipped unsupported Telegram document MIME household_id=%s update_id=%s",
                household.id,
                update.update_id,
            )
            self._record_daily_batch_warning(
                household.id, update.sent_at, "Archivo omitido por formato no soportado."
            )
            return TelegramIngestResult(
                status="invalid_media",
                household_id=household.id,
                reason="unsupported_mime",
            )

        # Download & validate magic bytes + streaming <= 10 MB
        try:
            assert update.attachment_file_id is not None
            downloaded = await self.outbound_port.download_file(
                update.attachment_file_id, max_bytes=MAX_TELEGRAM_FILE_BYTES
            )
        except InvalidMessagingMediaException as exc:
            logger.warning(
                "Rejected invalid Telegram media household_id=%s update_id=%s reason=%s",
                household.id,
                update.update_id,
                exc.__class__.__name__,
            )
            self._record_daily_batch_warning(
                household.id, update.sent_at, "Archivo omitido por formato o tamaño inválido."
            )
            return TelegramIngestResult(
                status="invalid_media",
                household_id=household.id,
                reason="invalid_media",
            )

        # Deduplication Layer 2: binary SHA-256 hash BEFORE OCR or Storage upload
        file_hash = hashlib.sha256(downloaded.content).hexdigest()
        existing_by_hash = self.source_item_repo.find_by_content_hash(household.id, file_hash)
        if (
            existing_by_hash is not None
            and (existing_item is None or existing_by_hash.id != existing_item.id)
            and existing_by_hash.processing_status != ProcessingStatus.FAILED
        ):
            logger.info(
                "Skipped duplicate Telegram media by SHA-256 household_id=%s update_id=%s",
                household.id,
                update.update_id,
            )
            return TelegramIngestResult(
                status="duplicate_skipped",
                household_id=household.id,
                reason="duplicate_content_hash",
            )

        # In-memory non-blocking OCR/PDF extraction with canonical extension from validated magic-bytes MIME
        raw_filename = update.attachment_file_name or downloaded.file_name
        filename = canonicalize_filename_for_mime(raw_filename, downloaded.mime_type)
        ocr_result = await _extract_text_non_blocking(
            self.ocr_extractor, downloaded.content, filename
        )
        if not ocr_result.is_success and downloaded.mime_type == "application/pdf":
            logger.warning(
                "Corrupt or unreadable Telegram PDF household_id=%s update_id=%s",
                household.id,
                update.update_id,
            )
            self._record_daily_batch_warning(
                household.id, update.sent_at, "Documento PDF omitido por no poder leerse."
            )
            return TelegramIngestResult(
                status="invalid_media",
                household_id=household.id,
                reason="corrupt_pdf",
            )

        ocr_text = (ocr_result.text or "").strip() if ocr_result.is_success else ""
        if ocr_text and effective_caption:
            consolidated_text = f"{ocr_text}\nNota adjunta: {effective_caption}"
        else:
            consolidated_text = ocr_text or effective_caption

        # Deduplication Layer 3: unique voucher code (Comprobante No. / CUS) BEFORE Storage upload
        voucher_code = extract_voucher_code(consolidated_text)
        existing_by_voucher = (
            self.source_item_repo.find_by_extracted_substring(household.id, voucher_code)
            if voucher_code
            else None
        )
        if (
            existing_by_voucher is not None
            and (existing_item is None or existing_by_voucher.id != existing_item.id)
            and existing_by_voucher.processing_status != ProcessingStatus.FAILED
        ):
            logger.info(
                "Skipped duplicate Telegram voucher by code household_id=%s update_id=%s",
                household.id,
                update.update_id,
            )
            return TelegramIngestResult(
                status="duplicate_skipped",
                household_id=household.id,
                reason="duplicate_voucher_code",
            )

        # Persist to private Storage ONLY after passing all 3 deduplication layers (reuse existing file on retry)
        newly_uploaded_path: Optional[str] = None
        if existing_item is not None and existing_item.storage_path:
            try:
                self.file_storage.get_file(existing_item.storage_path)
                storage_path = existing_item.storage_path
            except Exception:
                storage_path = self.file_storage.save_file(
                    household_id=household.id,
                    filename=filename,
                    content=downloaded.content,
                    mime_type=downloaded.mime_type,
                    subfolder="receipts",
                )
                newly_uploaded_path = storage_path
        else:
            storage_path = self.file_storage.save_file(
                household_id=household.id,
                filename=filename,
                content=downloaded.content,
                mime_type=downloaded.mime_type,
                subfolder="receipts",
            )
            newly_uploaded_path = storage_path

        source_type = (
            SourceType.TELEGRAM_DOCUMENT
            if downloaded.mime_type == "application/pdf"
            else SourceType.TELEGRAM_IMAGE
        )

        source_item_saved = False
        source_item: Optional[SourceItem] = None
        try:
            batch = self._get_or_create_daily_batch(household.id, update.sent_at)
            if existing_item is not None:
                source_item = existing_item
                source_item.original_text = effective_caption
                source_item.extracted_text = consolidated_text
                source_item.storage_path = storage_path
                source_item.content_hash = file_hash
                source_item.attachment_name = filename
                source_item.media_group_id = update.media_group_id
                source_item.processing_status = ProcessingStatus.PENDING
            else:
                source_item = SourceItem(
                    id="",
                    household_id=household.id,
                    import_batch_id=batch.id,
                    source_type=source_type,
                    original_text=effective_caption,
                    extracted_text=consolidated_text,
                    sender=update.sender_name,
                    occurred_at=update.sent_at,
                    storage_path=storage_path,
                    content_hash=file_hash,
                    processing_status=ProcessingStatus.PENDING,
                    attachment_name=filename,
                    external_message_id=ext_msg_id,
                    media_group_id=update.media_group_id,
                )
            self.source_item_repo.save(source_item)
            source_item_saved = True

            if not consolidated_text:
                # Honest reporting when image produced zero readable OCR text and had no caption
                source_item.mark_failed()
                self.source_item_repo.save(source_item)
                batch.record_streamed_item(
                    succeeded=False,
                    warning="Imagen recibida sin texto legible ni nota descriptiva.",
                    occurred_at=update.sent_at,
                )
                self.batch_repo.save(batch)
                logger.warning(
                    "Telegram image had no readable OCR text or caption household_id=%s update_id=%s",
                    household.id,
                    update.update_id,
                )
                return TelegramIngestResult(
                    status="invalid_media",
                    household_id=household.id,
                    source_item_id=source_item.id,
                    candidate_created=False,
                    reason="unreadable_image",
                )

            candidates = await self.extract_and_index_service.process_items(
                household=household,
                source_items=[source_item],
                run_extraction=True,
                run_indexing=True,
            )

            source_item.mark_processed(extracted_text=consolidated_text)
            self.source_item_repo.save(source_item)

            batch.record_streamed_item(succeeded=True, occurred_at=update.sent_at)
            self.batch_repo.save(batch)

            candidate_id = candidates[0].id if candidates else None
            logger.info(
                "Ingested Telegram attachment household_id=%s update_id=%s source_type=%s candidate_created=%s",
                household.id,
                update.update_id,
                source_type.value,
                bool(candidates),
            )
            return TelegramIngestResult(
                status="processed",
                household_id=household.id,
                source_item_id=source_item.id,
                candidate_created=bool(candidates),
                candidate_id=candidate_id,
            )
        except Exception as exc:
            if source_item_saved and source_item is not None:
                # Keep referenced Storage object intact for idempotent retry and record honest FAILED status
                try:
                    source_item.mark_failed()
                    self.source_item_repo.save(source_item)
                except Exception:
                    pass
                if isinstance(
                    exc,
                    (
                        LLMValidationException,
                        LLMClientErrorException,
                        EmbeddingClientErrorException,
                        DomainException,
                    ),
                ):
                    try:
                        self._record_daily_batch_warning(
                            household.id,
                            update.sent_at,
                            "Un comprobante recibido no pudo interpretarse automáticamente.",
                        )
                    except Exception:
                        pass
            elif newly_uploaded_path is not None:
                # DB row was never persisted: delete newly uploaded file so zero orphan files remain
                try:
                    self.file_storage.delete_file(newly_uploaded_path)
                except Exception:
                    pass
            raise

    async def _ingest_text(
        self,
        *,
        household,
        update: IncomingMessagingUpdate,
        ext_msg_id: str,
        existing_item: Optional[SourceItem] = None,
    ) -> TelegramIngestResult:
        text = (update.text or "").strip()
        if not is_substantive_message(text):
            return TelegramIngestResult(
                status="ignored",
                household_id=household.id,
                reason="non_substantive_chatter",
            )

        batch = self._get_or_create_daily_batch(household.id, update.sent_at)
        if existing_item is not None:
            source_item = existing_item
            source_item.original_text = text
            source_item.extracted_text = text
            source_item.processing_status = ProcessingStatus.PENDING
        else:
            source_item = SourceItem(
                id="",
                household_id=household.id,
                import_batch_id=batch.id,
                source_type=SourceType.TELEGRAM_TEXT,
                original_text=text,
                extracted_text=text,
                sender=update.sender_name,
                occurred_at=update.sent_at,
                processing_status=ProcessingStatus.PENDING,
                external_message_id=ext_msg_id,
            )
        self.source_item_repo.save(source_item)

        try:
            candidates = await self.extract_and_index_service.process_items(
                household=household,
                source_items=[source_item],
                run_extraction=True,
                run_indexing=True,
            )
            source_item.mark_processed(extracted_text=text)
            self.source_item_repo.save(source_item)
        except Exception as exc:
            try:
                source_item.mark_failed()
                self.source_item_repo.save(source_item)
            except Exception:
                pass
            if isinstance(
                exc,
                (
                    LLMValidationException,
                    LLMClientErrorException,
                    EmbeddingClientErrorException,
                    DomainException,
                ),
            ):
                try:
                    self._record_daily_batch_warning(
                        household.id,
                        update.sent_at,
                        "Un mensaje con posible movimiento no pudo interpretarse automáticamente.",
                    )
                except Exception:
                    pass
            raise

        batch.record_streamed_item(succeeded=True, occurred_at=update.sent_at)
        self.batch_repo.save(batch)

        candidate_id = candidates[0].id if candidates else None
        logger.info(
            "Ingested Telegram text household_id=%s update_id=%s candidate_created=%s",
            household.id,
            update.update_id,
            bool(candidates),
        )
        return TelegramIngestResult(
            status="processed",
            household_id=household.id,
            source_item_id=source_item.id,
            candidate_created=bool(candidates),
            candidate_id=candidate_id,
        )

    def _get_or_create_daily_batch(self, household_id: str, occurred_at: datetime) -> ImportBatch:
        day_str = occurred_at.strftime("%Y-%m-%d")
        filename = f"Grupo de Telegram · {day_str}"
        existing = self.batch_repo.get_by_filename(
            household_id=household_id,
            source_type=SourceType.TELEGRAM_TEXT,
            original_filename=filename,
        )
        if existing is not None:
            return existing
        batch = ImportBatch.create(
            household_id=household_id,
            source_type=SourceType.TELEGRAM_TEXT,
            original_filename=filename,
        )
        self.batch_repo.save(batch)
        return batch

    def _record_daily_batch_warning(
        self, household_id: str, occurred_at: datetime, warning: str
    ) -> None:
        batch = self._get_or_create_daily_batch(household_id, occurred_at)
        batch.record_streamed_item(succeeded=False, warning=warning, occurred_at=occurred_at)
        self.batch_repo.save(batch)
