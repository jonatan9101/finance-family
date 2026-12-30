from datetime import datetime, timezone
import logging
import os
from typing import Any, Dict, List, Optional
import httpx
from backend.app.application.ports.messaging_gateway import (
    DownloadedMediaFile,
    IncomingMessagingUpdate,
    InvalidMessagingMediaException,
    MessagingOutboundPort,
    MessagingUpdateSourcePort,
    TransientMessagingError,
)
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.infrastructure.messaging.log_security import configure_messaging_log_security


logger = logging.getLogger(__name__)

MAX_MEDIA_BYTES = 10 * 1024 * 1024  # 10 MB

_UNSUPPORTED_MEDIA_KEYS = (
    "sticker",
    "voice",
    "audio",
    "video",
    "video_note",
    "animation",
    "poll",
    "contact",
    "location",
    "venue",
    "dice",
    "game",
)

_MIME_TO_EXTENSION = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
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


class TelegramBotApiAdapter(MessagingUpdateSourcePort, MessagingOutboundPort):
    """Official Telegram Bot API adapter using httpx Long Polling (read-only passive mode, $0/month)."""

    def __init__(
        self,
        bot_token: str,
        *,
        base_url: str = "https://api.telegram.org",
        client: Optional[httpx.AsyncClient] = None,
    ) -> None:
        if not bot_token or not bot_token.strip():
            raise ValueError("bot_token is required for TelegramBotApiAdapter.")
        configure_messaging_log_security()
        self._bot_token = bot_token.strip()
        self._base_url = base_url.strip().rstrip("/")
        self._client = client
        self._timeout = httpx.Timeout(connect=10.0, read=40.0, write=15.0, pool=10.0)

    def _api_url(self, method: str) -> str:
        return f"{self._base_url}/bot{self._bot_token}/{method}"

    def _file_url(self, file_path: str) -> str:
        clean = file_path.lstrip("/")
        return f"{self._base_url}/file/bot{self._bot_token}/{clean}"

    async def get_updates(
        self,
        offset: Optional[int],
        timeout_seconds: int = 30,
    ) -> List[IncomingMessagingUpdate]:
        payload: Dict[str, Any] = {
            "timeout": max(0, int(timeout_seconds)),
            "allowed_updates": ["message"],
        }
        if offset is not None:
            payload["offset"] = int(offset)

        try:
            if self._client is not None:
                response = await self._client.post(
                    self._api_url("getUpdates"),
                    json=payload,
                    timeout=self._timeout,
                )
            else:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    response = await client.post(self._api_url("getUpdates"), json=payload)
        except httpx.HTTPError as exc:
            raise TransientMessagingError(
                f"Error de red consultando Telegram getUpdates ({exc.__class__.__name__})."
            ) from exc

        if response.status_code in (429, 500, 502, 503, 504):
            raise TransientMessagingError(
                f"Telegram getUpdates respondió HTTP {response.status_code}."
            )
        if response.status_code != 200:
            raise TransientMessagingError(
                f"Telegram getUpdates falló con HTTP {response.status_code}."
            )

        data = response.json()
        if not data.get("ok"):
            raise TransientMessagingError("Telegram getUpdates devolvió ok=false.")

        updates: List[IncomingMessagingUpdate] = []
        for raw_update in data.get("result") or []:
            parsed = self._parse_update(raw_update)
            if parsed is not None:
                updates.append(parsed)
        return updates

    async def download_file(
        self,
        external_file_id: str,
        max_bytes: int = MAX_MEDIA_BYTES,
    ) -> DownloadedMediaFile:
        if not external_file_id or not external_file_id.strip():
            raise InvalidMessagingMediaException("external_file_id inválido.")

        limit = min(int(max_bytes), MAX_MEDIA_BYTES) if max_bytes > 0 else MAX_MEDIA_BYTES

        async def _run_download(client: httpx.AsyncClient) -> DownloadedMediaFile:
            try:
                meta_resp = await client.post(
                    self._api_url("getFile"),
                    json={"file_id": external_file_id.strip()},
                    timeout=httpx.Timeout(connect=10.0, read=15.0, write=10.0, pool=10.0),
                )
            except httpx.HTTPError as exc:
                raise TransientMessagingError(
                    f"Error de red en Telegram getFile ({exc.__class__.__name__})."
                ) from exc

            if meta_resp.status_code in (429, 500, 502, 503, 504):
                raise TransientMessagingError(
                    f"Telegram getFile respondió HTTP {meta_resp.status_code}."
                )
            if meta_resp.status_code != 200:
                raise InvalidMessagingMediaException(
                    f"Telegram getFile rechazó el archivo (HTTP {meta_resp.status_code})."
                )

            meta_json = meta_resp.json()
            result = meta_json.get("result") or {}
            if not meta_json.get("ok") or not result.get("file_path"):
                raise InvalidMessagingMediaException("Telegram getFile no retornó file_path válido.")

            declared_size = result.get("file_size")
            if declared_size is not None and int(declared_size) > limit:
                raise InvalidMessagingMediaException(
                    f"El archivo excede el límite máximo permitido ({limit} bytes)."
                )

            file_path = str(result["file_path"])
            chunks: List[bytes] = []
            total = 0
            try:
                async with client.stream(
                    "GET",
                    self._file_url(file_path),
                    timeout=httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0),
                ) as stream_resp:
                    if stream_resp.status_code in (429, 500, 502, 503, 504):
                        raise TransientMessagingError(
                            f"Descarga Telegram respondió HTTP {stream_resp.status_code}."
                        )
                    if stream_resp.status_code != 200:
                        raise InvalidMessagingMediaException(
                            f"No se pudo descargar el archivo desde Telegram (HTTP {stream_resp.status_code})."
                        )
                    async for chunk in stream_resp.aiter_bytes():
                        if not chunk:
                            continue
                        total += len(chunk)
                        if total > limit:
                            raise InvalidMessagingMediaException(
                                f"El archivo descargado excede el límite máximo permitido ({limit} bytes)."
                            )
                        chunks.append(chunk)
            except httpx.HTTPError as exc:
                raise TransientMessagingError(
                    f"Error de red descargando archivo de Telegram ({exc.__class__.__name__})."
                ) from exc

            content = b"".join(chunks)
            detected_mime = detect_supported_mime_by_magic_bytes(content)
            if not detected_mime:
                raise InvalidMessagingMediaException(
                    "Formato de archivo no soportado según validación de firma binaria."
                )

            base_name = os.path.basename(file_path) or "telegram_attachment"
            expected_ext = _MIME_TO_EXTENSION[detected_mime]
            if not os.path.splitext(base_name)[1]:
                base_name = f"{base_name}{expected_ext}"

            return DownloadedMediaFile(
                content=content,
                mime_type=detected_mime,
                file_name=base_name,
                size_bytes=len(content),
            )

        if self._client is not None:
            return await _run_download(self._client)
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            return await _run_download(client)

    async def send_message(self, external_chat_id: str, text: str) -> None:
        """Sends the single brief pairing confirmation in Telegram (short timeout, non-fatal on failure)."""
        short_timeout = httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)
        payload = {"chat_id": external_chat_id, "text": text}
        try:
            if self._client is not None:
                resp = await self._client.post(
                    self._api_url("sendMessage"),
                    json=payload,
                    timeout=short_timeout,
                )
            else:
                async with httpx.AsyncClient(timeout=short_timeout) as client:
                    resp = await client.post(self._api_url("sendMessage"), json=payload)
            if resp.status_code != 200:
                logger.warning(
                    "Telegram sendMessage returned HTTP %s for chat_id=%s",
                    resp.status_code,
                    external_chat_id,
                )
        except httpx.HTTPError as exc:
            logger.warning(
                "Telegram sendMessage failed (%s) for chat_id=%s",
                exc.__class__.__name__,
                external_chat_id,
            )

    @staticmethod
    def _parse_update(raw: Dict[str, Any]) -> Optional[IncomingMessagingUpdate]:
        if not isinstance(raw, dict):
            return None
        # Strictly ignore edited_message, channel_post, message_reaction, etc.
        message = raw.get("message")
        if not isinstance(message, dict):
            return None

        update_id = raw.get("update_id")
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        message_id = message.get("message_id")
        if update_id is None or chat_id is None or message_id is None:
            return None

        sender = message.get("from") or {}
        first = str(sender.get("first_name") or "").strip()
        last = str(sender.get("last_name") or "").strip()
        full_name = f"{first} {last}".strip()
        sender_name = full_name or (str(sender.get("username") or "").strip() or None)

        raw_date = message.get("date")
        sent_at = (
            datetime.fromtimestamp(int(raw_date), tz=timezone.utc)
            if isinstance(raw_date, (int, float))
            else datetime.now(timezone.utc)
        )

        migrate_to = message.get("migrate_to_chat_id")
        migrate_to_chat_id = str(migrate_to) if migrate_to is not None else None

        attachment_file_id: Optional[str] = None
        attachment_mime_type: Optional[str] = None
        attachment_file_name: Optional[str] = None
        attachment_size_bytes: Optional[int] = None

        photos = message.get("photo")
        document = message.get("document")
        if isinstance(photos, list) and photos:
            largest = photos[-1]
            if isinstance(largest, dict) and largest.get("file_id"):
                attachment_file_id = str(largest["file_id"])
                attachment_mime_type = "image/jpeg"
                attachment_file_name = f"telegram_photo_{message_id}.jpg"
                if largest.get("file_size") is not None:
                    attachment_size_bytes = int(largest["file_size"])
        elif isinstance(document, dict) and document.get("file_id"):
            attachment_file_id = str(document["file_id"])
            attachment_mime_type = (
                str(document["mime_type"]).strip().lower()
                if document.get("mime_type")
                else None
            )
            attachment_file_name = (
                str(document["file_name"]).strip()
                if document.get("file_name")
                else f"telegram_doc_{message_id}"
            )
            if document.get("file_size") is not None:
                attachment_size_bytes = int(document["file_size"])

        is_unsupported = any(k in message for k in _UNSUPPORTED_MEDIA_KEYS) and attachment_file_id is None

        return IncomingMessagingUpdate(
            update_id=int(update_id),
            provider=MessagingProvider.TELEGRAM,
            chat_id=str(chat_id),
            chat_type=str(chat.get("type") or "").strip().lower(),
            chat_title=(str(chat["title"]).strip() if chat.get("title") else None),
            message_id=int(message_id),
            sender_name=sender_name,
            sent_at=sent_at,
            text=message.get("text"),
            caption=message.get("caption"),
            media_group_id=(
                str(message["media_group_id"]) if message.get("media_group_id") is not None else None
            ),
            attachment_file_id=attachment_file_id,
            attachment_mime_type=attachment_mime_type,
            attachment_file_name=attachment_file_name,
            attachment_size_bytes=attachment_size_bytes,
            is_unsupported_media=is_unsupported,
            migrate_to_chat_id=migrate_to_chat_id,
        )
