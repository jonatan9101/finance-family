import io
import logging
from typing import List
from pypdf import PdfReader
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult


logger = logging.getLogger(__name__)


class PdfAndOcrTextExtractor(ImageTextExtractor):
    """Composite ImageTextExtractor respecting SRP:

    - Detects PDFs strictly via '%PDF-' magic bytes and extracts text with pure-Python ``pypdf``
      (enforcing MAX_PDF_PAGES=10), falling back to ``image_ocr`` on embedded images (up to 5)
      for scanned PDFs.
    - Delegates real image formats (JPEG/PNG/WEBP magic bytes or ordinary image files) directly to
      the injected ``image_ocr`` (e.g. TesseractImageTextExtractor), even if misnamed with '.pdf'.
    """

    PDF_MAGIC_PREFIX = b"%PDF-"
    MAX_PDF_PAGES = 10
    MAX_EMBEDDED_IMAGES = 5

    def __init__(
        self,
        image_ocr: ImageTextExtractor,
        *,
        max_pdf_pages: int = MAX_PDF_PAGES,
        max_embedded_images: int = MAX_EMBEDDED_IMAGES,
    ) -> None:
        self.image_ocr = image_ocr
        self.max_pdf_pages = max_pdf_pages
        self.max_embedded_images = max_embedded_images

    @staticmethod
    def _has_known_image_magic(data: bytes) -> bool:
        if data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n"):
            return True
        if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return True
        return False

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        if not image_bytes:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="El archivo está vacío.",
            )

        is_pdf_magic = image_bytes.startswith(self.PDF_MAGIC_PREFIX)
        if is_pdf_magic:
            return self._extract_pdf_text(image_bytes, filename)

        if self._has_known_image_magic(image_bytes):
            return self.image_ocr.extract_text(image_bytes, filename)

        is_pdf_name = (filename or "").lower().endswith(".pdf")
        if is_pdf_name:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="Archivo PDF inválido: la firma binaria no corresponde a un PDF.",
            )

        return self.image_ocr.extract_text(image_bytes, filename)

    def _extract_pdf_text(self, pdf_bytes: bytes, filename: str) -> OCRResult:
        try:
            reader = PdfReader(io.BytesIO(pdf_bytes))
            page_count = len(reader.pages)
        except Exception as exc:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message=f"No se pudo leer el documento PDF ({exc.__class__.__name__}).",
            )

        if page_count == 0:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="El documento PDF no contiene páginas.",
            )

        if page_count > self.max_pdf_pages:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message=f"El documento PDF excede el límite máximo de {self.max_pdf_pages} páginas.",
            )

        extracted_pages: List[str] = []
        for page_index, page in enumerate(reader.pages):
            try:
                page_text = (page.extract_text() or "").strip()
            except Exception as exc:
                logger.warning(
                    "Failed to extract text from PDF page %d (%s)",
                    page_index + 1,
                    exc.__class__.__name__,
                )
                page_text = ""
            if page_text:
                extracted_pages.append(page_text)

        combined_text = "\n".join(extracted_pages).strip()
        if combined_text:
            return OCRResult(
                text=combined_text,
                confidence=0.95,
                is_success=True,
                metadata={
                    "extractor": "pypdf",
                    "pages": page_count,
                    "filename": filename,
                },
            )

        # Fallback: run OCR on embedded images for scanned PDFs (capped at max_embedded_images)
        ocr_texts: List[str] = []
        processed_images = 0
        for page_index, page in enumerate(reader.pages):
            if processed_images >= self.max_embedded_images:
                break
            try:
                page_images = list(getattr(page, "images", []))
            except Exception as exc:
                logger.warning(
                    "Failed to inspect embedded images on PDF page %d (%s)",
                    page_index + 1,
                    exc.__class__.__name__,
                )
                page_images = []
            for img_index, image_file in enumerate(page_images):
                if processed_images >= self.max_embedded_images:
                    break
                img_bytes = getattr(image_file, "data", b"")
                if not img_bytes:
                    continue
                img_name = getattr(image_file, "name", None) or f"page_{page_index + 1}_img_{img_index + 1}.png"
                processed_images += 1
                ocr_res = self.image_ocr.extract_text(img_bytes, img_name)
                if ocr_res.is_success and ocr_res.text.strip():
                    ocr_texts.append(ocr_res.text.strip())

        combined_ocr = "\n".join(ocr_texts).strip()
        if combined_ocr:
            return OCRResult(
                text=combined_ocr,
                confidence=0.80,
                is_success=True,
                metadata={
                    "extractor": "pypdf_embedded_ocr",
                    "pages": page_count,
                    "embedded_images_processed": processed_images,
                    "filename": filename,
                },
            )

        return OCRResult(
            text="",
            confidence=0.0,
            is_success=False,
            error_message="El documento PDF no contiene texto legible.",
            metadata={
                "extractor": "pypdf",
                "pages": page_count,
                "embedded_images_processed": processed_images,
                "filename": filename,
            },
        )
