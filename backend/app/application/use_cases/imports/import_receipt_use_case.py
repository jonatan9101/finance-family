from dataclasses import dataclass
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

        # 1. Store image privately
        storage_path = self.file_storage.save_file(
            household_id=request.household_id,
            filename=request.filename,
            content=request.file_bytes,
            mime_type=request.mime_type,
            subfolder="receipts",
        )

        # 2. Create batch
        batch = ImportBatch.create(
            household_id=request.household_id,
            source_type=SourceType.IMAGE,
            original_filename=request.filename,
        )
        batch.start_processing()
        self.batch_repo.save(batch)

        try:
            # 3. Perform OCR
            ocr_result = self.ocr_extractor.extract_text(request.file_bytes, request.filename)

            # 4. Create SourceItem
            source_item = SourceItem(
                id="",
                household_id=request.household_id,
                import_batch_id=batch.id,
                source_type=SourceType.IMAGE,
                original_text="",
                extracted_text=ocr_result.text,
                storage_path=storage_path,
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
