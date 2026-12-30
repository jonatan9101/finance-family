from typing import List
import uuid
from backend.app.domain.document_chunk.document_chunk import DocumentChunk
from backend.app.domain.source_item.source_item import SourceItem


class DocumentChunker:
    """Pure-Python application service for reproducible chunking of conversation items and receipts."""

    def __init__(self, max_chunk_chars: int = 400, overlap_chars: int = 50) -> None:
        self.max_chunk_chars = max_chunk_chars
        self.overlap_chars = overlap_chars

    @staticmethod
    def _deterministic_chunk_id(household_id: str, source_item_id: str, chunk_index: int) -> str:
        return str(
            uuid.uuid5(uuid.NAMESPACE_DNS, f"chunk:{household_id}:{source_item_id}:{chunk_index}")
        )

    def chunk_source_item(self, item: SourceItem) -> List[DocumentChunk]:
        """Creates reproducible DocumentChunk entities from a single SourceItem."""
        text = (item.extracted_text or item.original_text).strip()
        if not text:
            return []

        chunks: List[DocumentChunk] = []
        base_metadata = {
            "source_type": item.source_type.value,
            "sender": item.sender,
            "occurred_at": item.occurred_at.isoformat() if item.occurred_at else None,
            "line_number": item.line_number,
            "storage_path": item.storage_path,
            "attachment_name": item.attachment_name,
            "is_system_message": item.is_system_message,
        }

        if len(text) <= self.max_chunk_chars:
            header_prefix = f"[{item.sender}]: " if item.sender else ""
            formatted_content = f"{header_prefix}{text}"
            chunk = DocumentChunk(
                id=self._deterministic_chunk_id(item.household_id, item.id, 0),
                household_id=item.household_id,
                source_item_id=item.id,
                content=formatted_content,
                chunk_index=0,
                metadata={**base_metadata, "chunk_index": 0},
            )
            return [chunk]

        paragraphs = text.split("\n\n")
        chunk_idx = 0
        for p in paragraphs:
            clean_p = p.strip()
            if not clean_p:
                continue

            header_prefix = f"[{item.sender}]: " if item.sender else ""
            formatted_content = f"{header_prefix}{clean_p}"
            chunk = DocumentChunk(
                id=self._deterministic_chunk_id(item.household_id, item.id, chunk_idx),
                household_id=item.household_id,
                source_item_id=item.id,
                content=formatted_content,
                chunk_index=chunk_idx,
                metadata={**base_metadata, "chunk_index": chunk_idx},
            )
            chunks.append(chunk)
            chunk_idx += 1

        return chunks

    def chunk_source_items(self, items: List[SourceItem]) -> List[DocumentChunk]:
        """Chunks a sequence of source items reproducibly."""
        all_chunks: List[DocumentChunk] = []
        for item in items:
            chunks = self.chunk_source_item(item)
            all_chunks.extend(chunks)
        return all_chunks
