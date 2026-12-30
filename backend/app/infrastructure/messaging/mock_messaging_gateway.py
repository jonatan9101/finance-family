from typing import Dict, List, Optional, Tuple
from backend.app.application.ports.messaging_gateway import (
    DownloadedMediaFile,
    IncomingMessagingUpdate,
    InvalidMessagingMediaException,
    MessagingOutboundPort,
    MessagingUpdateSourcePort,
)
from backend.app.infrastructure.messaging.telegram_bot_api_adapter import (
    MAX_MEDIA_BYTES,
    detect_supported_mime_by_magic_bytes,
)


class MockMessagingGateway(MessagingUpdateSourcePort, MessagingOutboundPort):
    """Deterministic in-memory messaging gateway for unit, integration, security, and E2E tests."""

    def __init__(self) -> None:
        self._updates: List[IncomingMessagingUpdate] = []
        self._files: Dict[str, Tuple[bytes, str]] = {}
        self.sent_messages: List[Tuple[str, str]] = []
        self.get_updates_calls: List[Optional[int]] = []
        self.downloaded_file_ids: List[str] = []

    def enqueue_update(self, update: IncomingMessagingUpdate) -> None:
        self._updates.append(update)

    def enqueue_updates(self, updates: List[IncomingMessagingUpdate]) -> None:
        self._updates.extend(updates)

    def register_file(self, external_file_id: str, content: bytes, file_name: str = "receipt.jpg") -> None:
        self._files[external_file_id] = (content, file_name)

    async def get_updates(
        self,
        offset: Optional[int],
        timeout_seconds: int = 30,
    ) -> List[IncomingMessagingUpdate]:
        self.get_updates_calls.append(offset)
        if offset is None:
            return list(self._updates)
        return [u for u in self._updates if u.update_id >= offset]

    async def download_file(
        self,
        external_file_id: str,
        max_bytes: int = MAX_MEDIA_BYTES,
    ) -> DownloadedMediaFile:
        self.downloaded_file_ids.append(external_file_id)
        if external_file_id not in self._files:
            raise InvalidMessagingMediaException(f"Archivo simulado '{external_file_id}' no encontrado.")

        content, file_name = self._files[external_file_id]
        limit = min(int(max_bytes), MAX_MEDIA_BYTES) if max_bytes > 0 else MAX_MEDIA_BYTES
        if len(content) > limit:
            raise InvalidMessagingMediaException(
                f"El archivo excede el límite máximo permitido ({limit} bytes)."
            )

        detected_mime = detect_supported_mime_by_magic_bytes(content)
        if not detected_mime:
            raise InvalidMessagingMediaException(
                "Formato de archivo no soportado según validación de firma binaria."
            )

        return DownloadedMediaFile(
            content=content,
            mime_type=detected_mime,
            file_name=file_name,
            size_bytes=len(content),
        )

    async def send_message(self, external_chat_id: str, text: str) -> None:
        self.sent_messages.append((external_chat_id, text))
