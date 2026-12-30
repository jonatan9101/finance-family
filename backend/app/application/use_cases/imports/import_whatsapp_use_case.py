from dataclasses import dataclass, field
from typing import List, Optional
from backend.app.application.ports.conversation_parser import ConversationParser
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.financial_extractor import FinancialExtractor
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.ports.repositories.import_batch_repository import ImportBatchRepository
from backend.app.application.ports.repositories.source_item_repository import SourceItemRepository
from backend.app.application.ports.vector_repository import VectorRepository
from backend.app.application.services.document_chunker import DocumentChunker
from backend.app.application.services.extract_and_index_source_service import (
    ExtractAndIndexSourceService,
)
from backend.app.application.services.media_validation import MAX_WHATSAPP_MESSAGES
from backend.app.application.use_cases.exceptions import (
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
    sanitize_import_error_summary,
)
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import ImportStatus, ProcessingStatus, SourceType
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass(frozen=True)
class ImportWhatsAppRequest:
    household_id: str
    user_id: str
    filename: str
    content: str


@dataclass(frozen=True)
class ImportWhatsAppResponse:
    batch_id: str
    total_messages: int
    candidates_extracted: int
    status: str
    message: str


class ImportWhatsAppUseCase:
    """Use case to parse exported WhatsApp conversation, extract candidates and index RAG chunks."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        batch_repo: ImportBatchRepository,
        source_item_repo: SourceItemRepository,
        financial_entry_repo: FinancialEntryRepository,
        parser: ConversationParser,
        extractor: FinancialExtractor,
        chunker: DocumentChunker,
        vector_repo: VectorRepository,
        embedding_provider: EmbeddingProvider,
        extract_and_index_service: Optional[ExtractAndIndexSourceService] = None,
        max_messages: int = MAX_WHATSAPP_MESSAGES,
    ) -> None:
        self.household_repo = household_repo
        self.batch_repo = batch_repo
        self.source_item_repo = source_item_repo
        self.financial_entry_repo = financial_entry_repo
        self.parser = parser
        self.extractor = extractor
        self.chunker = chunker
        self.vector_repo = vector_repo
        self.embedding_provider = embedding_provider
        self.max_messages = max(1, int(max_messages))
        self.extract_and_index_service = extract_and_index_service or ExtractAndIndexSourceService(
            financial_entry_repo=financial_entry_repo,
            extractor=extractor,
            chunker=chunker,
            vector_repo=vector_repo,
            embedding_provider=embedding_provider,
        )

    async def execute(self, request: ImportWhatsAppRequest) -> ImportWhatsAppResponse:
        household = self.household_repo.get_by_id(request.household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {request.household_id} not found")
        if not household.is_member(request.user_id):
            raise UnauthorizedHouseholdAccessException(
                f"User {request.user_id} is not an authorized member of household {request.household_id}"
            )

        # 1. Create batch
        batch = ImportBatch.create(
            household_id=request.household_id,
            source_type=SourceType.WHATSAPP_TEXT,
            original_filename=request.filename,
        )
        batch.start_processing()
        self.batch_repo.save(batch)

        persisted_items = []
        try:
            # 2. Parse text
            source_items = self.parser.parse(
                text=request.content,
                household_id=request.household_id,
                import_batch_id=batch.id,
            )
            if not source_items:
                batch.mark_completed(total_items=0, processed_items=0)
                self.batch_repo.save(batch)
                return ImportWhatsAppResponse(
                    batch_id=batch.id,
                    total_messages=0,
                    candidates_extracted=0,
                    status=batch.status.value,
                    message="No se detectaron mensajes válidos en el archivo.",
                )

            if len(source_items) > self.max_messages:
                raise InvariantViolationException(
                    f"La conversación supera el límite máximo permitido de {self.max_messages} mensajes por carga."
                )

            # Filter out duplicate messages already imported in this household (idempotency invariant)
            new_source_items = []
            seen_hashes = set()
            duplicates_skipped = 0
            for item in source_items:
                if item.content_hash in seen_hashes:
                    duplicates_skipped += 1
                    continue
                existing_wa = self.source_item_repo.find_by_content_hash(
                    request.household_id, item.content_hash
                )
                if existing_wa is not None and existing_wa.processing_status != ProcessingStatus.FAILED:
                    duplicates_skipped += 1
                    continue
                if existing_wa is not None:
                    object.__setattr__(item, "id", existing_wa.id)
                seen_hashes.add(item.content_hash)
                new_source_items.append(item)

            if not new_source_items:
                batch.mark_completed(total_items=len(source_items), processed_items=len(source_items))
                self.batch_repo.save(batch)
                return ImportWhatsAppResponse(
                    batch_id=batch.id,
                    total_messages=len(source_items),
                    candidates_extracted=0,
                    status=batch.status.value,
                    message=f"Todos los mensajes ({duplicates_skipped}) ya habían sido importados anteriormente. No se crearon duplicados.",
                )

            self.source_item_repo.save_all(new_source_items)
            persisted_items = new_source_items

            # 3 & 4. Extract candidates, match accounts, and index RAG via shared service
            extracted_candidates = await self.extract_and_index_service.process_items(
                household=household,
                source_items=new_source_items,
                run_extraction=True,
                run_indexing=True,
            )

            for item in new_source_items:
                item.mark_processed()
            self.source_item_repo.save_all(new_source_items)

            batch.mark_completed(
                total_items=len(source_items),
                processed_items=len(source_items),
            )
            self.batch_repo.save(batch)

            return ImportWhatsAppResponse(
                batch_id=batch.id,
                total_messages=len(source_items),
                candidates_extracted=len(extracted_candidates),
                status=batch.status.value,
                message=(
                    f"Importación completada. Se procesaron {len(source_items)} mensajes y "
                    f"se identificaron {len(extracted_candidates)} candidatos de movimientos en estado Pendiente."
                ),
            )

        except Exception as e:
            if persisted_items:
                for item in persisted_items:
                    item.mark_failed()
                self.source_item_repo.save_all(persisted_items)
            if batch.status in (ImportStatus.PENDING, ImportStatus.PROCESSING):
                try:
                    batch.mark_failed(sanitize_import_error_summary(e))
                    self.batch_repo.save(batch)
                except Exception:
                    pass
            raise
