import os
from typing import Optional


MAX_RECEIPT_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_WHATSAPP_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_WHATSAPP_MESSAGES = 500

_MIME_TO_CANONICAL_EXT = {
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}

_COMPATIBLE_EXTS_BY_MIME = {
    "image/jpeg": (".jpg", ".jpeg"),
    "image/jpg": (".jpg", ".jpeg"),
    "image/png": (".png",),
    "image/webp": (".webp",),
    "application/pdf": (".pdf",),
}


def detect_supported_mime_by_magic_bytes(content: bytes) -> Optional[str]:
    """Detects real media MIME type strictly from binary magic bytes (ignoring untrusted headers/extensions)."""
    if not content:
        return None
    if content.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    if content.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def canonicalize_filename_for_mime(raw_filename: Optional[str], mime_type: str) -> str:
    """Derives a safe storage filename whose extension strictly matches the validated binary MIME type."""
    normalized_mime = (mime_type or "").lower().strip()
    canonical_ext = _MIME_TO_CANONICAL_EXT.get(normalized_mime, ".bin")
    allowed_exts = _COMPATIBLE_EXTS_BY_MIME.get(normalized_mime, (canonical_ext,))

    base_raw = os.path.basename((raw_filename or "").replace("\\", "/")).strip()
    if not base_raw:
        return f"comprobante{canonical_ext}"

    stem, ext = os.path.splitext(base_raw)
    clean_stem = stem.strip() or "comprobante"
    if ext.lower() in allowed_exts:
        return f"{clean_stem}{ext.lower()}"
    return f"{clean_stem}{canonical_ext}"
