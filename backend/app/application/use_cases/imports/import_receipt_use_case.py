from dataclasses import dataclass
import hashlib
import re
from typing import Optional
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.file_storage import FileStorage
from backend.app.application.ports.image_text_extractor import ImageTextExtractor
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.application.ports.vector_repository import VectorRepository
from backend.app.application.use_cases.exceptions import (
    DuplicateImportApplicationException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.knowledge.document_chunker import DocumentChunker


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
    """Use case to store receipt image, perform OCR, extract candidate and index chunks."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        batch_repo: ImportBatchRepository,
        source_item_repo: SourceItemRepository,
        financial_entry_repo: FinancialEntryRepository,
        file_storage: FileStorage,
        ocr_extractor: ImageTextExtractor,
        extractor: HybridFinancialExtractor,
        chunker: DocumentChunker,
        vector_repo: VectorRepository,
        embedding_provider: EmbeddingProvider,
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

    async def execute(self, request: ImportReceiptRequest) -> ImportReceiptResponse:
        household = self.household_repo.get_by_id(request.household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {request.household_id} not found")
        if not household.is_member(request.user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User {request.user_id} is not an authorized member of household {request.household_id}"
            )

        # 0. Deduplication Guard 1: Exact file SHA-256 hash within this household
        file_hash = hashlib.sha256(request.file_bytes).hexdigest()
        existing_by_hash = self.source_item_repo.find_by_content_hash(request.household_id, file_hash)
        if existing_by_hash:
            raise DuplicateImportApplicationException(
                "Esta imagen ya fue cargada anteriormente en este hogar. No se registró ningún movimiento duplicado."
            )

        # 1. Perform OCR before persisting so voucher-number duplicates are also blocked cleanly
        ocr_result = self.ocr_extractor.extract_text(request.file_bytes, request.filename)

        # Deduplication Guard 2: Same unique receipt/voucher number (Comprobante No. / CUS)
        voucher_code = self._extract_voucher_code(ocr_result.text)
        if voucher_code:
            existing_by_voucher = self.source_item_repo.find_by_extracted_substring(
                request.household_id, voucher_code
            )
            if existing_by_voucher:
                raise DuplicateImportApplicationException(
                    f"El comprobante No. {voucher_code} ya fue registrado anteriormente en este hogar. "
                    "No se creó un movimiento duplicado."
                )

        # 2. Store image privately
        storage_path = self.file_storage.save_file(
            household_id=request.household_id,
            filename=request.filename,
            content=request.file_bytes,
            mime_type=request.mime_type,
            subfolder="receipts",
        )

        # 3. Create batch
        batch = ImportBatch.create(
            household_id=request.household_id,
            source_type=SourceType.IMAGE,
            original_filename=request.filename,
        )
        batch.start_processing()
        self.batch_repo.save(batch)

        try:
            # 4. Create SourceItem with deterministic file content_hash
            source_item = SourceItem(
                id="",
                household_id=request.household_id,
                import_batch_id=batch.id,
                source_type=SourceType.IMAGE,
                original_text="",
                extracted_text=ocr_result.text,
                storage_path=storage_path,
                content_hash=file_hash,
                attachment_name=request.filename,
            )
            self.source_item_repo.save_all([source_item])

            # 5. Extract financial candidate & auto-suggest household account via Aggregate Root
            candidate = await self.extractor.extract_candidate(source_item)
            candidate_id = None
            if candidate:
                matched_account = household.match_account_from_text(ocr_result.text)
                if matched_account and not candidate.account_id:
                    candidate.account_id = matched_account.id
                self.financial_entry_repo.save(candidate)
                candidate_id = candidate.id

            # 6. Chunk & vector index
            chunks = self.chunker.chunk_source_item(source_item)
            if chunks:
                texts = [c.content for c in chunks]
                embeddings = await self.embedding_provider.embed(texts)
                self.vector_repo.save_embeddings(
                    household_id=request.household_id,
                    chunks=chunks,
                    embeddings=embeddings,
                    model_name=self.embedding_provider.model_name,
                    model_version="1",
                )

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

        except Exception as e:
            batch.mark_failed(str(e))
            self.batch_repo.save(batch)
            raise e

    @staticmethod
    def _extract_voucher_code(ocr_text: str) -> Optional[str]:
        """Extracts unique voucher identifiers (Comprobante No. / CUS) to block re-cropped duplicates."""
        if not ocr_text:
            return None
        patterns = [
            r"comprobante\s*(?:no\.?|n[úu]mero)?\s*:?\s*([A-Za-z0-9]{6,30})",
            r"\bcus\s*:?\s*(\d{6,20})\b",
        ]
        for pattern in patterns:
            m = re.search(pattern, ocr_text, re.IGNORECASE)
            if m:
                return m.group(1).strip()
        return None
