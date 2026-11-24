import io
import os
import shutil
import subprocess
import tempfile
from typing import Optional
from backend.app.application.ports.image_text_extractor import ImageTextExtractor, OCRResult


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
                error_message=f"Tesseract executable '{self.tesseract_cmd}' not found on system PATH.",
            )

        with tempfile.NamedTemporaryFile(suffix=os.path.splitext(filename)[1], delete=False) as tmp:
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
                return OCRResult(
                    text="",
                    confidence=0.0,
                    is_success=False,
                    error_message=result.stderr.strip() or "Tesseract execution failed",
                )

            extracted = result.stdout.strip()
            confidence = 0.85 if extracted else 0.0

            return OCRResult(
                text=extracted,
                confidence=confidence,
                is_success=True,
                metadata={"language": self.language, "filename": filename},
            )
        except Exception as exc:
            return OCRResult(
                text="",
                confidence=0.0,
                is_success=False,
                error_message=f"OCR processing error: {str(exc)}",
            )
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
