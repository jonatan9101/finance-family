import asyncio
from dataclasses import dataclass
import hashlib
from typing import Optional, Tuple
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.file_storage import FileStorage
from backend.app.application.ports.financial_extractor import FinancialExtractor
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.application.ports.vector_repository import VectorRepository
from backend.app.application.services.document_chunker import DocumentChunker
from backend.app.application.services.extract_and_index_source_service import (
    ExtractAndIndexSourceService,
    extract_voucher_code,
)
from backend.app.application.services.media_validation import (
    MAX_RECEIPT_UPLOAD_BYTES,
    canonicalize_filename_for_mime,
    detect_supported_mime_by_magic_bytes,
)
from backend.app.application.use_cases.exceptions import (
    DuplicateImportApplicationException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
    UnreadableReceiptApplicationException,
    sanitize_import_error_summary,
)
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import ImportStatus, ProcessingStatus, SourceType
from backend.app.domain.source_item.source_item import SourceItem


@dataclass(frozen=True)
class ImportReceiptRequest:
    household_id: str
    user_id: str
    filename: str
    file_bytes: bytes
    mime_type: str


@dataclass(frozen=True)
class ImportReceiptResponse:
    batch_id: str
    status: str
    extracted_text_preview: str
    candidate_created: bool
    candidate_id: Optional[str]
    message: str


class ImportReceiptUseCase:
    """Use case to store receipt image/PDF, perform OCR, extract candidate and index chunks atomically."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        batch_repo: ImportBatchRepository,
        source_item_repo: SourceItemRepository,
        financial_entry_repo: FinancialEntryRepository,
        file_storage: FileStorage,
        ocr_extractor: ImageTextExtractor,
        extractor: FinancialExtractor,
        chunker: DocumentChunker,
        vector_repo: VectorRepository,
        embedding_provider: EmbeddingProvider,
        extract_and_index_service: Optional[ExtractAndIndexSourceService] = None,
    ) -> None:
        self.household_repo = household_repo
        self.batch_repo = batch_repo
        self.source_item_repo = source_item_repo
        self.financial_entry_repo = financial_entry_repo
        self.file_storage = file_storage
        self.ocr_extractor = ocr_extractor
        self.extractor = extractor
        self.chunker = chunker
        self.vector_repo = vector_repo
        self.embedding_provider = embedding_provider
        self.extract_and_index_service = extract_and_index_service or ExtractAndIndexSourceService(
            financial_entry_repo=financial_entry_repo,
            extractor=extractor,
            chunker=chunker,
            vector_repo=vector_repo,
            embedding_provider=embedding_provider,
        )

    def _is_failed_retryable_item(
        self, household_id: str, item: SourceItem
    ) -> Tuple[bool, Optional[ImportBatch]]:
        batch = self.batch_repo.get_by_id(household_id, item.import_batch_id)
        if item.processing_status == ProcessingStatus.FAILED or (
            batch is not None and batch.status == ImportStatus.FAILED
        ):
            return True, batch
        return False, batch

    async def execute(self, request: ImportReceiptRequest) -> ImportReceiptResponse:
        household = self.household_repo.get_by_id(request.household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {request.household_id} not found")
        if not household.is_member(request.user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User {request.user_id} is not an authorized member of household {request.household_id}"
            )

        # 0a. Strict binary magic-bytes & size validation (never trust client Content-Type or raw extension)
        if not request.file_bytes:
            raise UnreadableReceiptApplicationException("El archivo del comprobante está vacío.")
        if len(request.file_bytes) > MAX_RECEIPT_UPLOAD_BYTES:
            raise UnreadableReceiptApplicationException(
                "El archivo del comprobante supera el tamaño máximo permitido (10 MB)."
            )
        detected_mime = detect_supported_mime_by_magic_bytes(request.file_bytes)
        if not detected_mime:
            raise UnreadableReceiptApplicationException(
                "El archivo no corresponde a una imagen (JPG, PNG, WEBP) o documento PDF válido."
            )
        canonical_filename = canonicalize_filename_for_mime(request.filename, detected_mime)

        reusable_item: Optional[SourceItem] = None
        reusable_batch: Optional[ImportBatch] = None

        # 0b. Deduplication Guard 1: Exact file SHA-256 hash within this household (retryable if prior batch FAILED)
        file_hash = hashlib.sha256(request.file_bytes).hexdigest()
        existing_by_hash = self.source_item_repo.find_by_content_hash(request.household_id, file_hash)
        if existing_by_hash is not None:
            is_retryable, prior_batch = self._is_failed_retryable_item(
                request.household_id, existing_by_hash
            )
            if not is_retryable:
                raise DuplicateImportApplicationException(
                    "Esta imagen ya fue cargada anteriormente en este hogar. No se registró ningún movimiento duplicado."
                )
            reusable_item = existing_by_hash
            reusable_batch = prior_batch

        # 1. Perform non-blocking OCR before persisting so unreadable files and voucher duplicates are blocked cleanly
        ocr_result = await self._run_ocr_non_blocking(request.file_bytes, canonical_filename)
        if not ocr_result.is_success:
            raise UnreadableReceiptApplicationException(
                ocr_result.error_message
                or "No pudimos leer el contenido de este comprobante. Verifica que el archivo sea legible e inténtalo nuevamente."
            )

        # Deduplication Guard 2: Same unique receipt/voucher number (Comprobante No. / CUS)
        voucher_code = self._extract_voucher_code(ocr_result.text)
        if voucher_code:
            existing_by_voucher = self.source_item_repo.find_by_extracted_substring(
                request.household_id, voucher_code
            )
            if existing_by_voucher is not None:
                is_voucher_retryable, voucher_batch = self._is_failed_retryable_item(
                    request.household_id, existing_by_voucher
                )
                if not is_voucher_retryable:
                    raise DuplicateImportApplicationException(
                        f"El comprobante No. {voucher_code} ya fue registrado anteriormente en este hogar. "
                        "No se creó un movimiento duplicado."
                    )
                if reusable_item is None:
                    reusable_item = existing_by_voucher
                    reusable_batch = voucher_batch

        source_type = SourceType.DOCUMENT if detected_mime == "application/pdf" else SourceType.IMAGE

        newly_uploaded_path: Optional[str] = None
        source_item_saved = False
        source_item: Optional[SourceItem] = None
        batch: Optional[ImportBatch] = None

        try:
            # 2. Store image/PDF privately (reusing previously uploaded object on failed-batch retry)
            if reusable_item is not None and reusable_item.storage_path:
                try:
                    self.file_storage.get_file(reusable_item.storage_path)
                    storage_path = reusable_item.storage_path
                except Exception:
                    storage_path = self.file_storage.save_file(
                        household_id=request.household_id,
                        filename=canonical_filename,
                        content=request.file_bytes,
                        mime_type=detected_mime,
                        subfolder="receipts",
                    )
                    newly_uploaded_path = storage_path
            else:
                storage_path = self.file_storage.save_file(
                    household_id=request.household_id,
                    filename=canonical_filename,
                    content=request.file_bytes,
                    mime_type=detected_mime,
                    subfolder="receipts",
                )
                newly_uploaded_path = storage_path

            # 3. Create or reactivate batch via ImportBatch.reset_for_retry()
            if reusable_batch is not None and reusable_batch.status in (
                ImportStatus.FAILED,
                ImportStatus.COMPLETED_WITH_WARNINGS,
            ):
                batch = reusable_batch
                batch.reset_for_retry()
            else:
                batch = ImportBatch.create(
                    household_id=request.household_id,
                    source_type=source_type,
                    original_filename=canonical_filename,
                )
            batch.start_processing()
            self.batch_repo.save(batch)

            # 4. Create or reuse SourceItem starting in PENDING status
            if reusable_item is not None:
                source_item = reusable_item
                source_item.import_batch_id = batch.id
                source_item.source_type = source_type
                source_item.extracted_text = ocr_result.text
                source_item.storage_path = storage_path
                source_item.content_hash = file_hash
                source_item.attachment_name = canonical_filename
                source_item.processing_status = ProcessingStatus.PENDING
            else:
                source_item = SourceItem(
                    id="",
                    household_id=request.household_id,
                    import_batch_id=batch.id,
                    source_type=source_type,
                    original_text="",
                    extracted_text=ocr_result.text,
                    storage_path=storage_path,
                    content_hash=file_hash,
                    processing_status=ProcessingStatus.PENDING,
                    attachment_name=canonical_filename,
                )
            self.source_item_repo.save_all([source_item])
            source_item_saved = True

            # 5 & 6. Extract financial candidate, suggest account, and index RAG via shared service
            candidates = await self.extract_and_index_service.process_items(
                household=household,
                source_items=[source_item],
                run_extraction=True,
                run_indexing=True,
            )
            candidate = candidates[0] if candidates else None
            candidate_id = candidate.id if candidate else None

            source_item.mark_processed(extracted_text=ocr_result.text)
            self.source_item_repo.save_all([source_item])

            batch.mark_completed(total_items=1, processed_items=1)
            self.batch_repo.save(batch)

            preview = ocr_result.text[:120] + ("..." if len(ocr_result.text) > 120 else "")
            return ImportReceiptResponse(
                batch_id=batch.id,
                status=batch.status.value,
                extracted_text_preview=preview,
                candidate_created=candidate is not None,
                candidate_id=candidate_id,
                message="Comprobante procesado exitosamente.",
            )

        except Exception as exc:
            if not source_item_saved and newly_uploaded_path is not None:
                try:
                    self.file_storage.delete_file(newly_uploaded_path)
                except Exception:
                    pass
            if source_item_saved and source_item is not None:
                try:
                    source_item.mark_failed()
                    self.source_item_repo.save_all([source_item])
                except Exception:
                    pass
            if batch is not None and batch.status in (
                ImportStatus.PENDING,
                ImportStatus.PROCESSING,
            ):
                try:
                    batch.mark_failed(sanitize_import_error_summary(exc))
                    self.batch_repo.save(batch)
                except Exception:
                    pass
            raise

    async def _run_ocr_non_blocking(self, file_bytes: bytes, filename: str) -> OCRResult:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return self.ocr_extractor.extract_text(file_bytes, filename)
        return await asyncio.to_thread(self.ocr_extractor.extract_text, file_bytes, filename)

    @staticmethod
    def _extract_voucher_code(ocr_text: str) -> Optional[str]:
        """Extracts unique voucher identifiers (Comprobante No. / CUS) via shared DRY helper."""
        return extract_voucher_code(ocr_text)
