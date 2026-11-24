from pathlib import Path
from backend.app.infrastructure.whatsapp.whatsapp_parser import WhatsAppTxtParser


FIXTURES_DIR = Path(__file__).resolve().parent.parent / "fixtures"


def test_parse_android_spanish_format() -> None:
    text = (FIXTURES_DIR / "whatsapp_android_es.txt").read_text(encoding="utf-8")
    parser = WhatsAppTxtParser()
    items = parser.parse(text, household_id="hh-1", import_batch_id="batch-1")

    assert len(items) == 6

    # Item 1: System message
    assert items[0].is_system_message
    assert "cifrados" in items[0].original_text

    # Item 2: Juan message
    assert items[1].sender == "Juan"
    assert items[1].original_text == "Pagué 45.000 de mercado en el Éxito."
    assert not items[1].is_system_message
    assert items[1].occurred_at is not None
    assert items[1].occurred_at.day == 15
    assert items[1].occurred_at.month == 11
    assert items[1].occurred_at.year == 2026
    assert items[1].content_hash != ""

    # Item 3: María salary message
    assert items[2].sender == "María"
    assert "1.500.000" in items[2].original_text

    # Item 4: Attachment
    assert items[3].attachment_name == "recibo_luz.jpg"

    # All items have correct household and batch
    for item in items:
        assert item.household_id == "hh-1"
        assert item.import_batch_id == "batch-1"


def test_parse_multiline_message() -> None:
    text = (FIXTURES_DIR / "whatsapp_multiline.txt").read_text(encoding="utf-8")
    parser = WhatsAppTxtParser()
    items = parser.parse(text, household_id="hh-1", import_batch_id="batch-2")

    assert len(items) == 2
    multiline_msg = items[0]
    assert multiline_msg.sender == "Juan"
    assert "Medicamento: 32.000" in multiline_msg.original_text
    assert "Total pagado 47.000" in multiline_msg.original_text
    assert "\n" in multiline_msg.original_text

    second_msg = items[1]
    assert second_msg.sender == "María"
    assert second_msg.original_text == "Perfecto amor, ya quedó registrado."


def test_parse_ios_format() -> None:
    text = (FIXTURES_DIR / "whatsapp_ios.txt").read_text(encoding="utf-8")
    parser = WhatsAppTxtParser()
    items = parser.parse(text, household_id="hh-1", import_batch_id="batch-3")

    assert len(items) == 3
    assert items[0].sender == "Juan"
    assert "Transferí 250.000" in items[0].original_text

    assert items[2].attachment_name == "comprobante_pago.png"
