"""Unit tests for PdfAndOcrTextExtractor (SRP composition with pypdf) and SourceType.DOCUMENT."""

import io
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from pypdf import PdfWriter
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.use_cases.imports.import_receipt_use_case import (
    ImportReceiptRequest,
    ImportReceiptUseCase,
)
from backend.app.bootstrap import build_container
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import SourceType
from backend.app.infrastructure.ocr.pdf_and_ocr_extractor import PdfAndOcrTextExtractor
from backend.tests.async_helper import run_sync


def _build_minimal_text_pdf(text: str) -> bytes:
    """Builds a minimal valid PDF containing a single page with Helvetica text."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 50 750 Td ({escaped}) Tj ET".encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream)} >> stream\n".encode("ascii") + stream + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for obj in objects:
        offsets.append(buf.tell())
        buf.write(obj)
    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    buf.write(b"0000000000 65535 f \n")
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(
        f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return buf.getvalue()


def _build_blank_pages_pdf(num_pages: int) -> bytes:
    writer = PdfWriter()
    for _ in range(num_pages):
        writer.add_blank_page(width=200, height=200)
    buf = io.BytesIO()
    writer.write(buf)
    return buf.getvalue()


class _SpyImageOcr(ImageTextExtractor):
    def __init__(self, reply_text: str = "Texto OCR imagen") -> None:
        self.calls: list[tuple[bytes, str]] = []
        self.reply_text = reply_text

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        self.calls.append((image_bytes, filename))
        return OCRResult(text=self.reply_text, confidence=0.85, is_success=True)


def test_tesseract_extractor_does_not_import_pypdf_srp() -> None:
    tesseract_file = (
        Path(__file__).resolve().parents[2]
        / "app"
        / "infrastructure"
        / "ocr"
        / "tesseract_extractor.py"
    )
    source = tesseract_file.read_text(encoding="utf-8")
    assert "pypdf" not in source


def test_pdf_and_ocr_extractor_reads_text_pdf_without_calling_image_ocr() -> None:
    spy_ocr = _SpyImageOcr()
    extractor = PdfAndOcrTextExtractor(image_ocr=spy_ocr)
    pdf_bytes = _build_minimal_text_pdf("Pago exitoso Comprobante No. 987654 Total pagado: $85.000")

    result = extractor.extract_text(pdf_bytes, "comprobante_pse.pdf")
    assert result.is_success is True
    assert "987654" in result.text
    assert "85.000" in result.text
    assert spy_ocr.calls == []


def test_pdf_and_ocr_extractor_delegates_images_to_image_ocr() -> None:
    spy_ocr = _SpyImageOcr("Total pagado: $42.000")
    extractor = PdfAndOcrTextExtractor(image_ocr=spy_ocr)

    result = extractor.extract_text(b"\x89PNG\r\n\x1a\nfake-png", "recibo.png")
    assert result.is_success is True
    assert result.text == "Total pagado: $42.000"
    assert len(spy_ocr.calls) == 1
    assert spy_ocr.calls[0][1] == "recibo.png"


def test_pdf_and_ocr_extractor_enforces_magic_bytes_page_limit_and_corrupt_pdf() -> None:
    spy_ocr = _SpyImageOcr()
    extractor = PdfAndOcrTextExtractor(image_ocr=spy_ocr)

    # Fake .pdf without %PDF- magic bytes
    fake_pdf = extractor.extract_text(b"not really a pdf", "falso.pdf")
    assert fake_pdf.is_success is False
    assert "PDF" in (fake_pdf.error_message or "")

    # Corrupt PDF starting with %PDF-
    corrupt_pdf = extractor.extract_text(b"%PDF-1.4\n<<<corrupt>>>", "danado.pdf")
    assert corrupt_pdf.is_success is False

    # Exceeds MAX_PDF_PAGES=10
    eleven_pages_pdf = _build_blank_pages_pdf(11)
    too_many = extractor.extract_text(eleven_pages_pdf, "largo.pdf")
    assert too_many.is_success is False
    assert "10" in (too_many.error_message or "")


def test_pdf_and_ocr_extractor_falls_back_to_ocr_on_embedded_images_capped_at_5() -> None:
    spy_ocr = _SpyImageOcr("Valor del pago: $120.000")
    extractor = PdfAndOcrTextExtractor(image_ocr=spy_ocr)
    fake_images = [SimpleNamespace(data=b"IMG", name=f"img_{i}.png") for i in range(7)]
    fake_page = MagicMock()
    fake_page.extract_text.return_value = ""
    fake_page.images = fake_images
    fake_reader = MagicMock()
    fake_reader.pages = [fake_page]

    with patch("backend.app.infrastructure.ocr.pdf_and_ocr_extractor.PdfReader", return_value=fake_reader):
        result = extractor.extract_text(b"%PDF-1.4\nscanned", "escaneado.pdf")

    assert result.is_success is True
    assert "120.000" in result.text
    assert len(spy_ocr.calls) == 5


def test_import_receipt_assigns_source_type_document_for_manual_pdf(tmp_path: Path) -> None:
    container = build_container(
        db_path=str(tmp_path / "pdf_receipt.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    hh = Household.create(name="Hogar PDF", creator_user_id="user-1")
    container.household_repo.save(hh)

    pdf_bytes = _build_minimal_text_pdf("Pago exitoso Comprobante No. 778899 Total pagado: $95.000")
    res = run_sync(
        container.import_receipt_uc.execute(
            ImportReceiptRequest(
                household_id=hh.id,
                user_id="user-1",
                filename="pse_luz.pdf",
                file_bytes=pdf_bytes,
                mime_type="application/pdf",
            )
        )
    )
    assert res.candidate_created is True
    batch = container.batch_repo.get_by_id(hh.id, res.batch_id)
    assert batch is not None
    assert batch.source_type == SourceType.DOCUMENT

    items = container.source_item_repo.list_by_batch(hh.id, batch.id)
    assert len(items) == 1
    assert items[0].source_type == SourceType.DOCUMENT


def test_blank_pdf_returns_is_success_false_and_page_errors_log_warnings(caplog) -> None:
    import logging

    spy_ocr = _SpyImageOcr(reply_text="")
    extractor = PdfAndOcrTextExtractor(image_ocr=spy_ocr)
    blank_pdf = _build_blank_pages_pdf(1)
    res_blank = extractor.extract_text(blank_pdf, "vacio.pdf")
    assert res_blank.is_success is False
    assert res_blank.text == ""

    broken_page = MagicMock()
    broken_page.extract_text.side_effect = RuntimeError("corrupt stream")
    type(broken_page).images = property(lambda self: (_ for _ in ()).throw(RuntimeError("corrupt xobject")))
    fake_reader = MagicMock()
    fake_reader.pages = [broken_page]

    with caplog.at_level(logging.WARNING):
        with patch("backend.app.infrastructure.ocr.pdf_and_ocr_extractor.PdfReader", return_value=fake_reader):
            res_err = extractor.extract_text(b"%PDF-1.4\nbroken", "broken.pdf")
    assert res_err.is_success is False
    assert "Failed to extract text from PDF page 1" in caplog.text
    assert "Failed to inspect embedded images on PDF page 1" in caplog.text


def test_ocr_runs_in_thread_without_blocking_asyncio_event_loop_and_canonicalizes_spoofed_extensions(
    tmp_path: Path,
) -> None:
    import asyncio
    from datetime import datetime, timezone
    import time
    from backend.app.application.ports.messaging_gateway import IncomingMessagingUpdate
    from backend.app.application.use_cases.financial_entries.get_movement_evidence_url import (
        derive_mime_type_from_path,
    )
    from backend.app.domain.shared.enums import ImportStatus, MessagingProvider, ProcessingStatus

    container = build_container(
        db_path=str(tmp_path / "m2_m3.db"),
        storage_dir=str(tmp_path / "uploads"),
        force_mock_ai=True,
    )
    hh = Household.create(name="Hogar Async OCR", creator_user_id="admin-1")
    container.household_repo.save(hh)
    t0 = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    code = container.manage_telegram_channel_uc.generate_pairing_code(hh.id, "admin-1", now=t0).code
    run_sync(
        container.handle_telegram_event_uc.execute(
            IncomingMessagingUpdate(
                update_id=1,
                provider=MessagingProvider.TELEGRAM,
                chat_id="-100777",
                chat_type="supergroup",
                chat_title="Familia",
                message_id=1,
                sender_name="Ana",
                sent_at=t0,
                text=f"/vincular {code}",
            ),
            now=t0,
        )
    )

    class _SlowImageOcr(ImageTextExtractor):
        def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
            time.sleep(0.15)
            if filename == "unreadable.png":
                return OCRResult(text="", confidence=0.0, is_success=False, error_message="Blurry")
            return OCRResult(
                text="Transferencia exitosa Bancolombia\nTotal pagado: $60.000",
                confidence=0.95,
                is_success=True,
            )

    composite_ocr = PdfAndOcrTextExtractor(_SlowImageOcr())
    container.ingest_telegram_message_uc.ocr_extractor = composite_ocr
    container.import_receipt_uc.ocr_extractor = composite_ocr
    gw = container.messaging_update_source

    # 1. Real PDF named "foto.png" -> stored with canonical ".pdf" extension & served as application/pdf
    real_pdf = _build_minimal_text_pdf("Pago exitoso Comprobante No. 654321 Total pagado: $75.000")
    gw.register_file("pdf_as_png", real_pdf, "foto.png")  # type: ignore[attr-defined]
    res_pdf = run_sync(
        container.ingest_telegram_message_uc.execute(
            IncomingMessagingUpdate(
                update_id=2,
                provider=MessagingProvider.TELEGRAM,
                chat_id="-100777",
                chat_type="supergroup",
                chat_title="Familia",
                message_id=2,
                sender_name="Ana",
                sent_at=t0,
                attachment_file_id="pdf_as_png",
                attachment_mime_type="image/png",
                attachment_file_name="foto.png",
            )
        )
    )
    assert res_pdf.status == "processed" and res_pdf.source_item_id is not None
    si_pdf = container.source_item_repo.get_by_id(hh.id, res_pdf.source_item_id)
    assert si_pdf is not None and si_pdf.storage_path is not None
    assert si_pdf.storage_path.endswith(".pdf")
    assert derive_mime_type_from_path(si_pdf.storage_path) == "application/pdf"

    # 2. Real PNG named "recibo.pdf" -> offloaded via asyncio.to_thread while concurrent coroutine ticks!
    real_png = b"\x89PNG\r\n\x1a\nREAL_PNG_PAYLOAD"
    gw.register_file("png_as_pdf", real_png, "recibo.pdf")  # type: ignore[attr-defined]
    ticks = {"count": 0}

    async def _concurrent_probe():
        async def _ticker():
            for _ in range(5):
                await asyncio.sleep(0.02)
                ticks["count"] += 1

        ticker_task = asyncio.create_task(_ticker())
        ingest_res = await container.ingest_telegram_message_uc.execute(
            IncomingMessagingUpdate(
                update_id=3,
                provider=MessagingProvider.TELEGRAM,
                chat_id="-100777",
                chat_type="supergroup",
                chat_title="Familia",
                message_id=3,
                sender_name="Ana",
                sent_at=t0,
                attachment_file_id="png_as_pdf",
                attachment_mime_type="application/pdf",
                attachment_file_name="recibo.pdf",
            )
        )
        await ticker_task
        return ingest_res

    res_png = asyncio.run(_concurrent_probe())
    assert ticks["count"] >= 3  # Proves event loop was NOT blocked during 150ms synchronous OCR!
    assert res_png.status == "processed" and res_png.source_item_id is not None
    si_png = container.source_item_repo.get_by_id(hh.id, res_png.source_item_id)
    assert si_png is not None and si_png.storage_path is not None
    assert si_png.storage_path.endswith(".png")
    assert derive_mime_type_from_path(si_png.storage_path) == "image/png"

    # 3. Unreadable image with empty caption -> SourceItem marked FAILED + daily batch COMPLETED_WITH_WARNINGS
    gw.register_file("unreadable_img", b"\x89PNG\r\n\x1a\nUNREADABLE", "unreadable.png")  # type: ignore[attr-defined]
    res_unread = run_sync(
        container.ingest_telegram_message_uc.execute(
            IncomingMessagingUpdate(
                update_id=4,
                provider=MessagingProvider.TELEGRAM,
                chat_id="-100777",
                chat_type="supergroup",
                chat_title="Familia",
                message_id=4,
                sender_name="Ana",
                sent_at=t0,
                attachment_file_id="unreadable_img",
                attachment_mime_type="image/png",
                attachment_file_name="unreadable.png",
                caption=None,
            )
        )
    )
    assert res_unread.status == "invalid_media"
    assert res_unread.reason == "unreadable_image"
    assert res_unread.source_item_id is not None
    si_unread = container.source_item_repo.get_by_id(hh.id, res_unread.source_item_id)
    assert si_unread is not None and si_unread.processing_status == ProcessingStatus.FAILED
    batches = container.batch_repo.list_by_household(hh.id)
    assert batches[0].status == ImportStatus.COMPLETED_WITH_WARNINGS
