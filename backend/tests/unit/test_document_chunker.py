from datetime import datetime, timezone
import pytest
from backend.app.domain.shared.enums import SourceType
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.knowledge.document_chunker import DocumentChunker


def test_chunking_reproducible_equality() -> None:
    item = SourceItem(
        id="item-test-1",
        household_id="hh-1",
        import_batch_id="batch-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_text="Pagué 45.000 de mercado en el Éxito",
        sender="Juan",
        occurred_at=datetime(2026, 11, 15, 8, 30, tzinfo=timezone.utc),
        line_number=2,
    )

    chunker = DocumentChunker()
    chunks1 = chunker.chunk_source_item(item)
    chunks2 = chunker.chunk_source_item(item)

    assert len(chunks1) == 1
    assert len(chunks2) == 1
    # Reproducible content and hash
    assert chunks1[0].content == chunks2[0].content
    assert chunks1[0].content_hash == chunks2[0].content_hash
    assert chunks1[0].content == "[Juan]: Pagué 45.000 de mercado en el Éxito"


def test_chunk_preserves_source_traceability() -> None:
    item = SourceItem(
        id="item-receipt-1",
        household_id="hh-42",
        import_batch_id="batch-5",
        source_type=SourceType.IMAGE,
        original_text="recibo.jpg",
        extracted_text="SUPERMERCADO ÉXITO\nTOTAL: $ 45.000\nFECHA: 15/11/2026",
        storage_path="hh-42/receipts/recibo.jpg",
        line_number=1,
    )

    chunker = DocumentChunker()
    chunks = chunker.chunk_source_item(item)

    assert len(chunks) == 1
    c = chunks[0]
    assert c.household_id == "hh-42"
    assert c.source_item_id == "item-receipt-1"
    assert c.metadata["storage_path"] == "hh-42/receipts/recibo.jpg"
    assert "TOTAL: $ 45.000" in c.content


def test_chunk_multiline_paragraphs() -> None:
    long_text = ("Párrafo uno con detalles del pago.\n\n" * 5) + ("Párrafo dos con el saldo final.\n\n" * 5)
    item = SourceItem(
        id="item-long",
        household_id="hh-1",
        import_batch_id="batch-1",
        source_type=SourceType.WHATSAPP_TEXT,
        original_text=long_text,
        sender="María",
    )

    chunker = DocumentChunker(max_chunk_chars=100)
    chunks = chunker.chunk_source_item(item)

    assert len(chunks) >= 2
    for idx, c in enumerate(chunks):
        assert c.chunk_index == idx
        assert c.household_id == "hh-1"
        assert c.source_item_id == "item-long"
