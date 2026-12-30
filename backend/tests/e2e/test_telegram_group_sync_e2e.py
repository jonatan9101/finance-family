"""End-to-end tests for Telegram Group Sync lifecycle, 24h restart recovery, hybrid RAG, and manual import coexistence."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import io
from pathlib import Path
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult
from backend.app.application.ports.messaging_gateway import IncomingMessagingUpdate
from backend.app.bootstrap import build_container, set_container
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.infrastructure.messaging.mock_messaging_gateway import MockMessagingGateway
from backend.app.infrastructure.ocr.pdf_and_ocr_extractor import PdfAndOcrTextExtractor
from backend.app.main import app
from backend.tests.asgi_client import DirectAsgiClient
from backend.tests.async_helper import run_sync


def _build_pdf_with_text(text: str) -> bytes:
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


class _MapImageOcr(ImageTextExtractor):
    def __init__(self, mapping: dict[str, str]) -> None:
        self.mapping = mapping

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        return OCRResult(text=self.mapping.get(filename, ""), confidence=0.9, is_success=True)


def _tg_update(**kwargs) -> IncomingMessagingUpdate:
    defaults = dict(
        update_id=1,
        provider=MessagingProvider.TELEGRAM,
        chat_id="-100777001",
        chat_type="supergroup",
        chat_title="Familia E2E",
        message_id=1,
        sender_name="Ana",
        sent_at=datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc),
    )
    defaults.update(kwargs)
    return IncomingMessagingUpdate(**defaults)


def test_telegram_group_sync_full_e2e_restart_recovery_and_manual_coexistence(tmp_path: Path) -> None:
    db_file = str(tmp_path / "telegram_e2e.db")
    storage_dir = str(tmp_path / "uploads")

    container = build_container(db_path=db_file, storage_dir=storage_dir, force_mock_ai=True)
    # Inject deterministic OCR map wrapped in real PdfAndOcrTextExtractor so PDFs parse via pypdf
    ocr_map = {
        "breb_photo.jpg": "Transferencia exitosa BreB\nComprobante No. 70011223\nTotal pagado: $120.000",
        "frutas.jpg": "",
        "album_a.jpg": "Transferencia exitosa Bancolombia\nComprobante No. 70011224\nTotal pagado: $30.000",
        "album_b.jpg": "Transferencia exitosa Bancolombia\nComprobante No. 70011225\nTotal pagado: $40.000",
    }
    container.ocr_extractor = PdfAndOcrTextExtractor(_MapImageOcr(ocr_map))
    container.ingest_telegram_message_uc.ocr_extractor = container.ocr_extractor
    container.import_receipt_uc.ocr_extractor = container.ocr_extractor
    set_container(container)
    client = DirectAsgiClient(app)

    admin_hdr = {"X-User-Id": "admin-e2e"}
    member_hdr = {"X-User-Id": "member-e2e"}

    # 1. Create household, add member & accounts
    hh_res = client.post("/api/households", json={"name": "Familia E2E", "default_currency": "COP"}, headers=admin_hdr)
    assert hh_res.status_code == 201
    hh_id = hh_res.json()["id"]
    assert client.post(
        f"/api/households/{hh_id}/members",
        json={"user_id": "member-e2e", "role": "member"},
        headers=admin_hdr,
    ).status_code == 200

    acc_banco = client.post(
        f"/api/households/{hh_id}/accounts",
        json={"name": "Bancolombia 7880", "account_type": "savings", "institution": "Bancolombia", "last4": "7880"},
        headers=admin_hdr,
    ).json()
    acc_cash = client.post(
        f"/api/households/{hh_id}/accounts",
        json={"name": "Efectivo", "account_type": "cash"},
        headers=admin_hdr,
    ).json()

    # 2. 3-step pairing via REST + poller
    pair_res = client.post(f"/api/households/{hh_id}/channels/telegram/pairing-code", headers=admin_hdr)
    assert pair_res.status_code == 201
    pair_cmd = pair_res.json()["command"]

    gw = container.messaging_update_source
    assert isinstance(gw, MockMessagingGateway)

    pdf_bytes = _build_pdf_with_text("Pago exitoso PSE Comprobante No. 70011226 Total pagado: $90.000")
    gw.register_file("f_breb", b"\xff\xd8\xff\xe0breb-receipt", "breb_photo.jpg")
    gw.register_file("f_frutas", b"\xff\xd8\xff\xe0non-bank-photo", "frutas.jpg")
    gw.register_file("f_alb_a", b"\xff\xd8\xff\xe0album-a", "album_a.jpg")
    gw.register_file("f_alb_b", b"\xff\xd8\xff\xe0album-b", "album_b.jpg")
    gw.register_file("f_pdf", pdf_bytes, "pse_energia.pdf")

    t0 = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    gw.enqueue_updates(
        [
            _tg_update(update_id=10, message_id=10, text=pair_cmd, sent_at=t0),
            # Text expense
            _tg_update(update_id=11, message_id=11, text="Pagué 64.500 en Farmatodo desde cuenta 7880", sent_at=t0 + timedelta(minutes=1)),
            # Substantive non-financial message (memory only, 0 candidates)
            _tg_update(update_id=12, message_id=12, text="Quedamos en revisar los útiles escolares el sábado por la mañana", sent_at=t0 + timedelta(minutes=2)),
            # Banking photo + caption
            _tg_update(
                update_id=13,
                message_id=13,
                attachment_file_id="f_breb",
                attachment_mime_type="image/jpeg",
                attachment_file_name="breb_photo.jpg",
                caption="Mercado semanal cuenta 7880",
                sent_at=t0 + timedelta(minutes=3),
            ),
            # Non-banking photo with financial caption
            _tg_update(
                update_id=14,
                message_id=14,
                attachment_file_id="f_frutas",
                attachment_mime_type="image/jpeg",
                attachment_file_name="frutas.jpg",
                caption="Compré frutas por 45.000 en efectivo",
                sent_at=t0 + timedelta(minutes=4),
            ),
            # Album (2 photos sharing caption on photo 1)
            _tg_update(
                update_id=15,
                message_id=15,
                media_group_id="mg-e2e",
                attachment_file_id="f_alb_a",
                attachment_mime_type="image/jpeg",
                attachment_file_name="album_a.jpg",
                caption="Servicios públicos cuenta 7880",
                sent_at=t0 + timedelta(minutes=5),
            ),
            _tg_update(
                update_id=16,
                message_id=16,
                media_group_id="mg-e2e",
                attachment_file_id="f_alb_b",
                attachment_mime_type="image/jpeg",
                attachment_file_name="album_b.jpg",
                caption=None,
                sent_at=t0 + timedelta(minutes=5),
            ),
            # PDF receipt document
            _tg_update(
                update_id=17,
                message_id=17,
                attachment_file_id="f_pdf",
                attachment_mime_type="application/pdf",
                attachment_file_name="pse_energia.pdf",
                caption="Factura energía cuenta 7880",
                sent_at=t0 + timedelta(minutes=6),
            ),
        ]
    )

    assert run_sync(container.telegram_polling_worker.poll_once()) == 8
    assert len(gw.sent_messages) == 1  # Strictly 1 pairing confirmation only

    # Verify channel active
    st = client.get(f"/api/households/{hh_id}/channels/telegram", headers=member_hdr).json()
    assert st["status"] == "active"
    assert st["status_label"] == "Escuchando mensajes e imágenes"

    # Verify 6 Pending candidates created (64500 + 120000 + 45000 + 30000 + 40000 + 90000 = 389500)
    pending = client.get(f"/api/households/{hh_id}/movements?status=pending", headers=member_hdr).json()
    assert len(pending) == 6
    assert {m["source_type"] for m in pending} == {"telegram_text", "telegram_image", "telegram_document"}

    # Official financial summary MUST remain 0.00 before human approval
    summary_before = client.get(f"/api/households/{hh_id}/reports/summary", headers=member_hdr).json()
    assert Decimal(summary_before["total_expense"]) == Decimal("0.00")
    assert summary_before["approved_count"] == 0
    assert summary_before["pending_count"] == 6

    # Check account suggestions + evidence-url + approve all 6
    pdf_mov = next(m for m in pending if m["source_type"] == "telegram_document")
    ev_url_res = client.get(f"/api/households/{hh_id}/movements/{pdf_mov['id']}/evidence-url", headers=member_hdr)
    assert ev_url_res.status_code == 200
    assert ev_url_res.headers.get("cache-control") == "no-store"
    assert ev_url_res.json()["mime_type"] == "application/pdf"
    ev_file_res = client.get(ev_url_res.json()["url"], headers=member_hdr)
    assert ev_file_res.status_code == 200
    assert ev_file_res.content == pdf_bytes

    frutas_mov = next(m for m in pending if Decimal(m["amount"]) == Decimal("45000.00"))
    assert frutas_mov["account_id"] == acc_cash["id"]
    assert pdf_mov["account_id"] == acc_banco["id"]

    for m in pending:
        app_res = client.post(
            f"/api/households/{hh_id}/movements/{m['id']}/approve",
            json={"account_id": m["account_id"] or acc_banco["id"]},
            headers=member_hdr,
        )
        assert app_res.status_code == 200

    summary_after = client.get(f"/api/households/{hh_id}/reports/summary", headers=member_hdr).json()
    assert Decimal(summary_after["total_expense"]) == Decimal("389500.00")
    assert summary_after["approved_count"] == 6

    # Hybrid AI query returns official totals + natural Telegram citations
    ask_res = client.post(
        f"/api/households/{hh_id}/ai/ask",
        json={"question": "¿Cuál es el total de gastos y qué acordamos sobre los útiles escolares?", "top_k": 5},
        headers=member_hdr,
    )
    assert ask_res.status_code == 200
    ask_body = ask_res.json()
    assert ask_body["sql_data"]["total_expense"] == "389500.00"
    assert any("Grupo de Telegram" in c["formatted_citation"] for c in ask_body["citations"])

    # 3. Simulate local shutdown (8h) and restart: cursor resumes cleanly from update_id=18 without duplicates
    set_container(None)  # type: ignore[arg-type]
    container2 = build_container(db_path=db_file, storage_dir=storage_dir, force_mock_ai=True)
    set_container(container2)
    client2 = DirectAsgiClient(app)

    gw2 = container2.messaging_update_source
    assert isinstance(gw2, MockMessagingGateway)
    # Telegram retains older updates (17) plus 2 new updates sent during the 8-hour downtime (18, 19)
    t_down = t0 + timedelta(hours=8)
    gw2.enqueue_updates(
        [
            _tg_update(update_id=17, message_id=17, text="Pagué 90.000 duplicado viejo", sent_at=t0 + timedelta(minutes=6)),
            _tg_update(update_id=18, message_id=18, text="Pagué 22.000 de taxi en efectivo", sent_at=t_down),
            _tg_update(update_id=19, message_id=19, text="Pagué 18.000 de almuerzo en efectivo", sent_at=t_down + timedelta(minutes=15)),
        ]
    )
    recovered = run_sync(container2.telegram_polling_worker.poll_once())
    assert recovered == 2  # Requested offset=18, skipped already-processed 17!
    assert gw2.get_updates_calls[0] == 18
    assert container2.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM) == 19

    pending_after_restart = client2.get(f"/api/households/{hh_id}/movements?status=pending", headers=member_hdr).json()
    assert len(pending_after_restart) == 2

    # 4. Manual coexistence without regressions (WhatsApp .txt + manual PDF upload)
    wa_chat = "28/12/2026, 09:00 - Papá: Pagué 52.000 de mercado en Carulla\n"
    res_wa = client2.post(
        f"/api/households/{hh_id}/imports/whatsapp",
        files={"file": ("chat_manual.txt", io.BytesIO(wa_chat.encode("utf-8")), "text/plain")},
        headers=admin_hdr,
    )
    assert res_wa.status_code == 201
    assert res_wa.json()["candidates_extracted"] == 1

    manual_pdf = _build_pdf_with_text("Pago exitoso PSE Comprobante No. 88990011 Total pagado: $75.000")
    res_pdf = client2.post(
        f"/api/households/{hh_id}/imports/receipt",
        files={"file": ("recibo_manual.pdf", io.BytesIO(manual_pdf), "application/pdf")},
        headers=admin_hdr,
    )
    assert res_pdf.status_code == 201
    assert res_pdf.json()["candidate_created"] is True
