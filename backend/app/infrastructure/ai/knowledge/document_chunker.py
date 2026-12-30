"""Backward-compatible re-export shim. DocumentChunker lives in application/services/."""

from backend.app.application.services.document_chunker import DocumentChunker

__all__ = ["DocumentChunker"]
