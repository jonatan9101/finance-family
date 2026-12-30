import re
from typing import List, Optional
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.application.ports.financial_extractor import FinancialExtractor
from backend.app.application.ports.repositories.financial_entry_repository import FinancialEntryRepository
from backend.app.application.ports.vector_repository import VectorRepository
from backend.app.application.services.document_chunker import DocumentChunker
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import ReviewStatus
from backend.app.domain.source_item.source_item import SourceItem


_VOUCHER_CODE_PATTERNS = (
    re.compile(r"comprobante\s*(?:no\.?|n[úu]mero)?\s*:?\s*([A-Za-z0-9]{6,30})", re.IGNORECASE),
    re.compile(r"\bcus\s*:?\s*(\d{6,20})\b", re.IGNORECASE),
)


def extract_voucher_code(text: Optional[str]) -> Optional[str]:
    """Extracts unique voucher identifiers (Comprobante No. / CUS) to block duplicate receipts across channels."""
    if not text:
        return None
    for pattern in _VOUCHER_CODE_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(1).strip()
    return None


class ExtractAndIndexSourceService:
    """Shared DRY application service for candidate extraction, account suggestion, and RAG indexing."""

    def __init__(
        self,
        financial_entry_repo: FinancialEntryRepository,
        extractor: FinancialExtractor,
        chunker: DocumentChunker,
        vector_repo: VectorRepository,
        embedding_provider: EmbeddingProvider,
    ) -> None:
        self.financial_entry_repo = financial_entry_repo
        self.extractor = extractor
        self.chunker = chunker
        self.vector_repo = vector_repo
        self.embedding_provider = embedding_provider

    async def process_items(
        self,
        household: Household,
        source_items: List[SourceItem],
        *,
        run_extraction: bool = True,
        run_indexing: bool = True,
    ) -> List[FinancialEntry]:
        """Runs extraction + Household account matching + chunking + embeddings atomically before DB writes."""
        pending_candidates: List[tuple[SourceItem, FinancialEntry]] = []
        all_chunks = []

        for item in source_items:
            if run_extraction:
                candidate = await self.extractor.extract_candidate(item)
                if candidate is not None:
                    matched_account = household.match_account_from_text(
                        item.extracted_text or item.original_text
                    )
                    if matched_account and not candidate.account_id:
                        candidate.account_id = matched_account.id
                    pending_candidates.append((item, candidate))

            if run_indexing:
                chunks = self.chunker.chunk_source_item(item)
                all_chunks.extend(chunks)

        embeddings: List[List[float]] = []
        if run_indexing and all_chunks:
            texts = [c.content for c in all_chunks]
            embeddings = await self.embedding_provider.embed(texts)

        created_candidates: List[FinancialEntry] = []
        find_existing = getattr(self.financial_entry_repo, "find_by_source_item_id", None)
        for item, candidate in pending_candidates:
            existing = find_existing(household.id, item.id) if callable(find_existing) else None
            if existing is not None:
                if existing.review_status != ReviewStatus.PENDING:
                    created_candidates.append(existing)
                    continue
                object.__setattr__(candidate, "id", existing.id)
            self.financial_entry_repo.save(candidate)
            created_candidates.append(candidate)

        if run_indexing and all_chunks:
            self.vector_repo.save_embeddings(
                household_id=household.id,
                chunks=all_chunks,
                embeddings=embeddings,
                model_name=self.embedding_provider.model_name,
                model_version="1",
            )

        return created_candidates
