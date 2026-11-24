from typing import Dict, Optional
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult


class MockImageTextExtractor(ImageTextExtractor):
    """Deterministic Mock OCR Extractor for automated testing and environments without Tesseract binary."""

    def __init__(
        self,
        default_text: str = "SUPERMERCADO ÉXITO NIT 890.900.608-9\nFACTURA DE VENTA: 12345\nFECHA: 15/11/2026\nTOTAL PAGADO: $ 45.000\nFORMA DE PAGO: TARJETA",
        fail_simulation: bool = False,
    ) -> None:
        self.default_text = default_text
        self.fail_simulation = fail_simulation
        self.custom_fixtures: Dict[str, str] = {
            "recibo_luz.jpg": "EMPRESAS PÚBLICAS DE MEDELLÍN EPM\nCUENTA DE COBRO ENERGÍA Y GAS\nTOTAL A PAGAR: $ 120.000\nFECHA VENCIMIENTO: 20/11/2026",
            "comprobante_pago.png": "BANCOLOMBIA COMPROBANTE DE TRANSFERENCIA\nVALOR: $ 250.000\nDESTINO: ADMINISTRACION EDIFICIO\nFECHA: 15/11/2026",
            "factura_farmacia.png": "DROGUERÍA LA REBAJA\nMEDICAMENTOS VARIOS\nTOTAL: $ 47.000\nFECHA: 15/11/2026",
        }

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        if not image_bytes:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="Image content is empty.",
            )

        if self.fail_simulation:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="Simulated OCR failure: unreadable or corrupted image.",
            )

        text = self.custom_fixtures.get(filename, self.default_text)
        return OCRResult(
            text=text,
            confidence=0.92,
            is_success=True,
            metadata={"source_file": filename, "mock": True},
        )
