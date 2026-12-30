import logging
import os
import shutil
import subprocess
import tempfile
from typing import Optional
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult


logger = logging.getLogger(__name__)
_ALLOWED_IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"})


def _safe_temp_image_suffix(image_bytes: bytes, filename: str) -> str:
    """Derives a safe temporary file extension from binary magic bytes or strict allowlist."""
    if image_bytes.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if len(image_bytes) >= 12 and image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
        return ".webp"
    ext = os.path.splitext(os.path.basename(filename or ""))[1].lower()
    if ext in _ALLOWED_IMAGE_SUFFIXES:
        return ext
    return ".img"


class TesseractImageTextExtractor(ImageTextExtractor):
    """Tesseract OCR adapter for Spanish text extraction from receipts and vouchers."""

    def __init__(
        self,
        tesseract_cmd: Optional[str] = None,
        language: str = "spa",
    ) -> None:
        self.tesseract_cmd = tesseract_cmd or os.getenv("TESSERACT_CMD", "tesseract")
        self.language = language

    def _resolve_command(self) -> Optional[str]:
        """Resolve the Tesseract binary path, including default Windows install locations."""
        resolved = shutil.which(self.tesseract_cmd)
        if resolved:
            return resolved
        if os.path.isfile(self.tesseract_cmd):
            return self.tesseract_cmd
        if self.tesseract_cmd == "tesseract" and os.name == "nt":
            windows_defaults = [
                r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
            ]
            for path in windows_defaults:
                if os.path.isfile(path):
                    return path
        return None

    def is_available(self) -> bool:
        """Check if Tesseract binary is available on the system."""
        return self._resolve_command() is not None

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        if not image_bytes:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="Image content is empty.",
            )

        resolved_cmd = self._resolve_command()
        if not resolved_cmd:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="OCR executable not found on system PATH.",
            )

        safe_suffix = _safe_temp_image_suffix(image_bytes, filename)
        with tempfile.NamedTemporaryFile(suffix=safe_suffix, delete=False) as tmp:
            tmp.write(image_bytes)
            tmp_path = tmp.name

        try:
            # Execute tesseract CLI
            cmd = [resolved_cmd, tmp_path, "stdout", "-l", self.language]
            # Auto-use project-local tessdata folder if the language model is stored there
            local_tessdata = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..", "..", "..", "tessdata")
            )
            if os.path.isfile(os.path.join(local_tessdata, f"{self.language}.traineddata")):
                cmd.extend(["--tessdata-dir", local_tessdata])
            result = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=15,
            )

            if result.returncode != 0:
                logger.warning("Tesseract exited with non-zero status code=%s", result.returncode)
                return OCRResult(
                    text="",
                    confidence=0.0,
                    is_success=False,
                    error_message="No pudimos leer el texto de la imagen. Verifica que el comprobante sea nítido y esté en un formato válido.",
                )

            extracted = result.stdout.strip()
            confidence = 0.85 if extracted else 0.0

            return OCRResult(
                text=extracted,
                confidence=confidence,
                is_success=True,
                metadata={"language": self.language, "filename": os.path.basename(filename or "")},
            )
        except Exception as exc:
            logger.warning("OCR processing failed (%s)", exc.__class__.__name__)
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message="No fue posible procesar la imagen del comprobante en este momento.",
            )
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
