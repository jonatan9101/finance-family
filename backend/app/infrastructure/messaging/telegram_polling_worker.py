import asyncio
import logging
import random
from typing import Dict, Optional, Tuple
import httpx
from backend.app.application.ports.ai_exceptions import (
    EmbeddingClientErrorException,
    EmbeddingDimensionMismatchException,
    EmbeddingException,
    LLMAuthenticationException,
    LLMClientErrorException,
    LLMException,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMValidationException,
)
from backend.app.application.ports.file_storage import (
    FileNotFoundStorageException,
    InvalidFileException,
    StorageException,
)
from backend.app.application.ports.messaging_gateway import (
    InvalidMessagingMediaException,
    MessagingUpdateSourcePort,
    TransientMessagingError,
)
from backend.app.application.ports.repositories.messaging_sync_cursor_repository import (
    MessagingSyncCursorRepository,
)
from backend.app.application.use_cases.channels.handle_telegram_channel_event_use_case import (
    HandleTelegramChannelEventUseCase,
)
from backend.app.application.use_cases.channels.ingest_telegram_message_use_case import (
    IngestTelegramMessageUseCase,
)
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.domain.shared.exceptions import DomainException
from backend.app.infrastructure.messaging.log_security import configure_messaging_log_security
from backend.app.infrastructure.persistence.database import Database


logger = logging.getLogger(__name__)

TELEGRAM_POLLER_LOCK_NAME = "finance_family_telegram_poller"

_CONFIGURATION_FATAL_EXCEPTIONS = (
    LLMAuthenticationException,
    EmbeddingDimensionMismatchException,
)

_NON_TRANSIENT_AI_EXCEPTIONS = (
    LLMAuthenticationException,
    LLMValidationException,
    LLMClientErrorException,
    EmbeddingDimensionMismatchException,
    EmbeddingClientErrorException,
)

_TRANSIENT_EXCEPTIONS = (
    TransientMessagingError,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMException,
    EmbeddingException,
    httpx.HTTPError,
    ConnectionError,
    TimeoutError,
)

_PERMANENT_POISON_EXCEPTIONS = (
    InvalidMessagingMediaException,
    InvalidFileException,
    FileNotFoundStorageException,
    DomainException,
    ValueError,
    KeyError,
    TypeError,
)


def _is_configuration_error(exc: Exception) -> bool:
    """Returns True for systemic AI credentials/dimension configuration errors that require operator fix."""
    return isinstance(exc, _CONFIGURATION_FATAL_EXCEPTIONS)


def _is_transient_error(exc: Exception) -> bool:
    """Classifies whether an exception is transient and safe to retry without advancing cursor.

    Evaluates specific non-transient AI and domain subclasses BEFORE parent LLMException/EmbeddingException.
    """
    if isinstance(exc, (_PERMANENT_POISON_EXCEPTIONS, _NON_TRANSIENT_AI_EXCEPTIONS)):
        return False
    if isinstance(exc, StorageException):
        return True
    if isinstance(exc, _TRANSIENT_EXCEPTIONS):
        return True
    exc_name = exc.__class__.__name__.lower()
    if any(tok in exc_name for tok in ("operationalerror", "interfaceerror", "timeout", "connection")):
        return True
    return False


class TelegramPollingWorker:
    """Async Long Polling worker managed by FastAPI lifespan with Database.try_advisory_lock().

    Strictly consumes MessagingUpdateSourcePort (ISP) and delegates events to cohesive use cases:
    - /vincular and migrate_to_chat_id -> HandleTelegramChannelEventUseCase
    - Messages and attachments -> IngestTelegramMessageUseCase

    Cursor & failure discipline (zero off-by-one, zero infinite loops on bad config):
    - Persists last_update_id = update.update_id (monotonic, never +1).
    - Applies +1 exclusively when building the ``offset`` argument for ``get_updates``.
    - Transient errors (429/503/network/DB) do NOT advance last_update_id and trigger exponential backoff + jitter.
    - Systemic configuration errors (401 bad API key / vector dimension mismatch) are NOT transient: they preserve
      last_update_id without discarding messages and stop run_loop cleanly after ``max_config_failures`` attempts.
    - Item-level permanent errors / poison pills (corrupt media, deterministic LLM schema validation failure)
      log a safe WARNING (metadata only) and advance last_update_id = update.update_id.
    - Empty polling cycles execute zero database queries.
    """

    def __init__(
        self,
        db: Database,
        update_source: MessagingUpdateSourcePort,
        cursor_repo: MessagingSyncCursorRepository,
        channel_event_uc: HandleTelegramChannelEventUseCase,
        ingest_message_uc: IngestTelegramMessageUseCase,
        *,
        poll_timeout_seconds: int = 30,
        lock_name: str = TELEGRAM_POLLER_LOCK_NAME,
        base_backoff_seconds: float = 2.0,
        max_backoff_seconds: float = 60.0,
        max_config_failures: int = 3,
    ) -> None:
        self.db = db
        self.update_source = update_source
        self.cursor_repo = cursor_repo
        self.channel_event_uc = channel_event_uc
        self.ingest_message_uc = ingest_message_uc
        self.poll_timeout_seconds = poll_timeout_seconds
        self.lock_name = lock_name
        self.base_backoff_seconds = base_backoff_seconds
        self.max_backoff_seconds = max_backoff_seconds
        self.max_config_failures = max(1, int(max_config_failures))

        self._cursor_initialized: bool = False
        self._last_update_id: Optional[int] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._task: Optional[asyncio.Task] = None
        self.degraded_reason: Optional[str] = None
        self.poison_pill_count: int = 0

    @property
    def is_degraded(self) -> bool:
        return self.degraded_reason is not None

    def _get_cached_last_update_id(self) -> Optional[int]:
        if not self._cursor_initialized:
            self._last_update_id = self.cursor_repo.get_last_update_id(MessagingProvider.TELEGRAM)
            self._cursor_initialized = True
        return self._last_update_id

    def _advance_cursor(self, update_id: int) -> None:
        self.cursor_repo.save_last_update_id(MessagingProvider.TELEGRAM, update_id)
        if self._last_update_id is None or update_id > self._last_update_id:
            self._last_update_id = update_id
        self._cursor_initialized = True

    async def poll_once(self) -> int:
        """Executes one polling cycle. Returns number of updates advanced."""
        last_id = self._get_cached_last_update_id()
        offset = (last_id + 1) if (last_id is not None and last_id > 0) else None

        updates = await self.update_source.get_updates(
            offset=offset,
            timeout_seconds=self.poll_timeout_seconds,
        )
        if not updates:
            # Zero additional database queries on empty cycles
            return 0

        ordered = sorted(updates, key=lambda u: u.update_id)

        # Pre-scan batch to share album captions across photos in the same (chat_id, media_group_id)
        shared_captions: Dict[Tuple[str, str], str] = {}
        for u in ordered:
            if u.media_group_id and u.caption and u.caption.strip():
                shared_captions[(u.chat_id, u.media_group_id)] = u.caption.strip()

        advanced_count = 0
        for update in ordered:
            try:
                if HandleTelegramChannelEventUseCase.is_channel_event(update):
                    await self.channel_event_uc.execute(update)
                else:
                    shared_cap = (
                        shared_captions.get((update.chat_id, update.media_group_id))
                        if update.media_group_id
                        else None
                    )
                    await self.ingest_message_uc.execute(update, shared_caption=shared_cap)

                self._advance_cursor(update.update_id)
                self.degraded_reason = None
                advanced_count += 1
            except Exception as exc:
                if _is_configuration_error(exc):
                    self.degraded_reason = exc.__class__.__name__
                    logger.error(
                        "Configuration error processing Telegram update_id=%s (%s); cursor preserved",
                        update.update_id,
                        exc.__class__.__name__,
                    )
                    raise
                if _is_transient_error(exc):
                    logger.warning(
                        "Transient error processing Telegram update_id=%s (%s); cursor preserved for retry",
                        update.update_id,
                        exc.__class__.__name__,
                    )
                    raise
                # Permanent per-item poison pill / validation error: log metadata only and advance cursor
                self.poison_pill_count += 1
                logger.warning(
                    "Permanent error (poison pill) on Telegram update_id=%s (%s); advancing cursor",
                    update.update_id,
                    exc.__class__.__name__,
                )
                self._advance_cursor(update.update_id)
                advanced_count += 1

        return advanced_count

    async def run_loop(self) -> None:
        configure_messaging_log_security()
        if self._stop_event is None:
            self._stop_event = asyncio.Event()

        with self.db.try_advisory_lock(self.lock_name) as acquired:
            if not acquired:
                logger.info(
                    "TelegramPollingWorker did not acquire lock '%s'; standing by as secondary worker",
                    self.lock_name,
                )
                return

            logger.info("TelegramPollingWorker acquired lock '%s' and started polling", self.lock_name)
            consecutive_failures = 0
            consecutive_config_failures = 0

            while not self._stop_event.is_set():
                try:
                    await self.poll_once()
                    consecutive_failures = 0
                    consecutive_config_failures = 0
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    if _is_configuration_error(exc):
                        consecutive_config_failures += 1
                        self.degraded_reason = exc.__class__.__name__
                        if consecutive_config_failures >= self.max_config_failures:
                            logger.error(
                                "TelegramPollingWorker stopping after %s consecutive configuration failures (%s); cursor preserved",
                                consecutive_config_failures,
                                exc.__class__.__name__,
                            )
                            break

                    consecutive_failures += 1
                    backoff = min(
                        self.base_backoff_seconds * (2 ** (consecutive_failures - 1)),
                        self.max_backoff_seconds,
                    )
                    jitter = random.uniform(0.0, min(1.0, backoff * 0.25))
                    wait_seconds = backoff + jitter
                    logger.warning(
                        "TelegramPollingWorker failure #%s (%s); backing off %.2fs",
                        consecutive_failures,
                        exc.__class__.__name__,
                        wait_seconds,
                    )
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=wait_seconds)
                    except asyncio.TimeoutError:
                        pass

            logger.info("TelegramPollingWorker stopped cleanly")

    async def start(self) -> None:
        if self._task is not None and not self._task.done():
            return
        self._stop_event = asyncio.Event()
        self._task = asyncio.create_task(self.run_loop(), name="telegram-polling-worker")

    async def stop(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
