from dataclasses import dataclass, field
from typing import List, Optional
from backend.app.application.ports.conversation_parser import ConversationParser
from backend.app.application.ports.embedding_provider import EmbeddingProvider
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
from backend.app.domain.shared.enums import ImportStatus, SourceType
from backend.app.infrastructure.ai.extraction.hybrid_extractor import HybridFinancialExtractor
from backend.app.infrastructure.ai.knowledge.document_chunker import DocumentChunker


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
        extractor: HybridFinancialExtractor,
        chunker: DocumentChunker,
        vector_repo: VectorRepository,
        embedding_provider: EmbeddingProvider,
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

            # Filter out duplicate messages already imported in this household (idempotency invariant)
            new_source_items = []
            seen_hashes = set()
            duplicates_skipped = 0
            for item in source_items:
                if item.content_hash in seen_hashes:
                    duplicates_skipped += 1
                    continue
                if self.source_item_repo.find_by_content_hash(request.household_id, item.content_hash):
                    duplicates_skipped += 1
                    continue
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

            # 3. Extract candidates and chunks (only for genuinely new messages)
            extracted_candidates = []
            all_chunks = []

            for item in new_source_items:
                candidate = await self.extractor.extract_candidate(item)
                if candidate:
                    matched_account = household.match_account_from_text(
                        item.extracted_text or item.original_text
                    )
                    if matched_account and not candidate.account_id:
                        candidate.account_id = matched_account.id
                    extracted_candidates.append(candidate)
                    self.financial_entry_repo.save(candidate)

                chunks = self.chunker.chunk_source_item(item)
                all_chunks.extend(chunks)

            # 4. Embed & save vector chunks
            if all_chunks:
                texts = [c.content for c in all_chunks]
                embeddings = await self.embedding_provider.embed(texts)
                self.vector_repo.save_embeddings(
                    household_id=request.household_id,
                    chunks=all_chunks,
                    embeddings=embeddings,
                    model_name=self.embedding_provider.model_name,
                    model_version="1",
                )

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
            batch.mark_failed(str(e))
            self.batch_repo.save(batch)
            raise e
