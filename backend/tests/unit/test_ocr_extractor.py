import pytest
from backend.app.infrastructure.ocr.mock_ocr import MockImageTextExtractor
from backend.app.infrastructure.ocr.tesseract_extractor import TesseractImageTextExtractor


def test_mock_ocr_extraction_with_fixture() -> None:
    extractor = MockImageTextExtractor()
    result = extractor.extract_text(b"fake_image_bytes", "recibo_luz.jpg")

    assert result.is_success is True
    assert result.confidence == 0.92
    assert "TOTAL A PAGAR: $ 120.000" in result.text
    assert "EMPRESAS PÚBLICAS" in result.text
    assert result.error_message is None


def test_mock_ocr_empty_image() -> None:
    extractor = MockImageTextExtractor()
    result = extractor.extract_text(b"", "empty.jpg")

    assert result.is_success is False
    assert result.confidence == 0.0
    assert "empty" in result.error_message.lower()


def test_mock_ocr_simulated_failure() -> None:
    extractor = MockImageTextExtractor(fail_simulation=True)
    result = extractor.extract_text(b"corrupted_bytes", "blurry.jpg")

    assert result.is_success is False
    assert "unreadable" in result.error_message.lower()


def test_tesseract_graceful_handling_when_binary_missing() -> None:
    # Use non-existent binary path to test resilience
    extractor = TesseractImageTextExtractor(tesseract_cmd="non_existent_tesseract_binary")
    assert extractor.is_available() is False

    result = extractor.extract_text(b"some_bytes", "receipt.jpg")
    assert result.is_success is False
    assert "not found" in result.error_message
