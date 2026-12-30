from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional, Protocol
from backend.app.domain.shared.enums import MessagingProvider


class MessagingGatewayException(Exception):
    """Base exception for external messaging gateway operations."""
    pass


class TransientMessagingError(MessagingGatewayException):
    """Retryable transport/rate-limit/server error (cursor must NOT advance)."""
    pass


class InvalidMessagingMediaException(MessagingGatewayException):
    """Permanent media validation error (size limit, magic bytes, unsupported format)."""
    pass


@dataclass(frozen=True)
class IncomingMessagingUpdate:
    """Provider-agnostic incoming event DTO from an external messaging platform."""

    update_id: int
    provider: MessagingProvider
    chat_id: str
    chat_type: str
    chat_title: Optional[str]
    message_id: int
    sender_name: Optional[str]
    sent_at: datetime
    text: Optional[str] = None
    caption: Optional[str] = None
    media_group_id: Optional[str] = None
    attachment_file_id: Optional[str] = None
    attachment_mime_type: Optional[str] = None
    attachment_file_name: Optional[str] = None
    attachment_size_bytes: Optional[int] = None
    is_unsupported_media: bool = False
    migrate_to_chat_id: Optional[str] = None


@dataclass(frozen=True)
class DownloadedMediaFile:
    """Validated media payload downloaded from an external messaging platform."""

    content: bytes
    mime_type: str
    file_name: str
    size_bytes: int


class MessagingUpdateSourcePort(Protocol):
    """ISP read-only polling port consumed exclusively by the polling worker."""

    async def get_updates(
        self,
        offset: Optional[int],
        timeout_seconds: int = 30,
    ) -> List[IncomingMessagingUpdate]:
        """Fetches pending incoming updates starting from offset."""
        ...


class MessagingOutboundPort(Protocol):
    """ISP media-download and single-confirmation outbound port consumed by use cases."""

    async def download_file(
        self,
        external_file_id: str,
        max_bytes: int = 10_485_760,
    ) -> DownloadedMediaFile:
        """Downloads and validates a media file within max_bytes."""
        ...

    async def send_message(self, external_chat_id: str, text: str) -> None:
        """Sends a brief message (invoked exclusively for the one-time RF-02 pairing confirmation)."""
        ...
