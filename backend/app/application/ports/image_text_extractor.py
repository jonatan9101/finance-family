from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Protocol


@dataclass(frozen=True)
class OCRResult:
    text: str
    confidence: float
    is_success: bool
    error_message: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


class ImageTextExtractor(Protocol):
    """Port for extracting text from receipt images."""

    def extract_text(self, image_bytes: bytes, filename: str) -> OCRResult:
        """Extract text from raw image bytes using OCR."""
        ...
