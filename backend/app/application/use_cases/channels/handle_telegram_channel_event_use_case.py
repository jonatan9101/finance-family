from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import logging
import re
from typing import List, Optional
from backend.app.application.ports.messaging_gateway import (
    IncomingMessagingUpdate,
    MessagingOutboundPort,
)
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.channels.manage_telegram_channel_use_case import (
    hash_pairing_code,
    normalize_pairing_code,
)
from backend.app.domain.shared.enums import MessagingProvider
from backend.app.domain.shared.exceptions import DomainException


logger = logging.getLogger(__name__)

PAIRING_COMMAND_RE = re.compile(
    r"^\s*/vincular(?:@[A-Za-z0-9_]+)?(?:\s+([A-Za-z0-9-]+))?\s*$",
    re.IGNORECASE,
)

PAIRING_CONFIRMATION_MESSAGE = (
    "Grupo conectado en modo lectura con tu hogar. No responderé a los mensajes del chat."
)

ALLOWED_GROUP_CHAT_TYPES = frozenset({"group", "supergroup"})


class PairingRateLimiter:
    """Bounded in-memory rate limiter for failed /vincular attempts.

    Enforces both per-chat throttling (max 5 failures / 10 min per chat_id)
    and a global distributed-guessing cap (max 30 failures / 10 min across all chats).
    """

    def __init__(
        self,
        max_attempts: int = 5,
        window_seconds: int = 600,
        max_tracked_chats: int = 500,
        max_global_attempts: int = 30,
    ) -> None:
        self.max_attempts = max_attempts
        self.max_global_attempts = max(max_attempts, int(max_global_attempts))
        self.window = timedelta(seconds=window_seconds)
        self.max_tracked_chats = max_tracked_chats
        self._attempts: OrderedDict[str, List[datetime]] = OrderedDict()
        self._global_attempts: List[datetime] = []

    def _prune_global(self, now: datetime) -> List[datetime]:
        cutoff = now - self.window
        self._global_attempts = [ts for ts in self._global_attempts if ts >= cutoff]
        return self._global_attempts

    def _prune(self, chat_id: str, now: datetime) -> List[datetime]:
        cutoff = now - self.window
        recent = [ts for ts in self._attempts.get(chat_id, []) if ts >= cutoff]
        if recent:
            self._attempts[chat_id] = recent
            self._attempts.move_to_end(chat_id)
        elif chat_id in self._attempts:
            del self._attempts[chat_id]
        return recent

    def is_limited(self, chat_id: str, now: datetime) -> bool:
        if len(self._prune_global(now)) >= self.max_global_attempts:
            return True
        recent = self._prune(chat_id, now)
        return len(recent) >= self.max_attempts

    def record_failure(self, chat_id: str, now: datetime) -> None:
        self._prune_global(now)
        self._global_attempts.append(now)
        recent = self._prune(chat_id, now)
        recent.append(now)
        self._attempts[chat_id] = recent
        self._attempts.move_to_end(chat_id)
        while len(self._attempts) > self.max_tracked_chats:
            self._attempts.popitem(last=False)

    def reset(self, chat_id: str) -> None:
        self._attempts.pop(chat_id, None)


@dataclass(frozen=True)
class TelegramChannelEventResult:
    action: str  # "linked" | "migrated" | "ignored"
    household_id: Optional[str] = None
    reason: Optional[str] = None


class HandleTelegramChannelEventUseCase:
    """Cohesive use case for Telegram channel lifecycle events (/vincular and migrate_to_chat_id).

    Depends exclusively on MessagingOutboundPort (ISP) and HouseholdRepository.
    """

    def __init__(
        self,
        household_repo: HouseholdRepository,
        outbound_port: MessagingOutboundPort,
        rate_limiter: Optional[PairingRateLimiter] = None,
    ) -> None:
        self.household_repo = household_repo
        self.outbound_port = outbound_port
        self.rate_limiter = rate_limiter or PairingRateLimiter()

    @staticmethod
    def is_channel_event(update: IncomingMessagingUpdate) -> bool:
        if update.migrate_to_chat_id:
            return True
        text = (update.text or "").strip()
        return bool(text and text.lower().startswith("/vincular"))

    async def execute(
        self,
        update: IncomingMessagingUpdate,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramChannelEventResult:
        current = now or datetime.now(timezone.utc)

        if update.migrate_to_chat_id:
            return self._handle_chat_migration(update, current)

        text = (update.text or "").strip()
        match = PAIRING_COMMAND_RE.match(text)
        if not match:
            return TelegramChannelEventResult(action="ignored", reason="not_a_pairing_command")

        # Strict group/supergroup restriction: private chats and channels ignored in silence
        if update.chat_type not in ALLOWED_GROUP_CHAT_TYPES:
            return TelegramChannelEventResult(action="ignored", reason="disallowed_chat_type")

        if self.rate_limiter.is_limited(update.chat_id, current):
            logger.warning(
                "Telegram pairing rate limit exceeded for update_id=%s",
                update.update_id,
            )
            return TelegramChannelEventResult(action="ignored", reason="rate_limited")

        raw_code = match.group(1)
        if not raw_code:
            self.rate_limiter.record_failure(update.chat_id, current)
            return TelegramChannelEventResult(action="ignored", reason="missing_code")

        # Exclusive 1-to-1 isolation: never re-link a group already belonging to another household
        existing_household = self.household_repo.get_by_messaging_chat(
            MessagingProvider.TELEGRAM, update.chat_id
        )
        if existing_household is not None:
            self.rate_limiter.record_failure(update.chat_id, current)
            return TelegramChannelEventResult(action="ignored", reason="chat_already_linked")

        normalized_code = normalize_pairing_code(raw_code)
        code_hash = hash_pairing_code(normalized_code)

        household = self.household_repo.get_by_pairing_code_hash(
            MessagingProvider.TELEGRAM, code_hash
        )
        if household is None:
            self.rate_limiter.record_failure(update.chat_id, current)
            return TelegramChannelEventResult(action="ignored", reason="invalid_or_unknown_code")

        channel = household.get_messaging_channel(MessagingProvider.TELEGRAM)
        if channel is None or channel.is_pairing_expired(current):
            self.rate_limiter.record_failure(update.chat_id, current)
            return TelegramChannelEventResult(action="ignored", reason="expired_code")

        try:
            household.complete_messaging_pairing(
                provider=MessagingProvider.TELEGRAM,
                external_chat_id=update.chat_id,
                external_chat_title=update.chat_title,
                now=current,
            )
        except DomainException:
            self.rate_limiter.record_failure(update.chat_id, current)
            return TelegramChannelEventResult(action="ignored", reason="domain_rejected")

        # Atomic conditional update eliminates lost-update races with concurrent web regeneration/unlink
        committed = self.household_repo.complete_messaging_pairing_atomic(
            household=household,
            provider=MessagingProvider.TELEGRAM,
            expected_pairing_code_hash=code_hash,
        )
        if not committed:
            return TelegramChannelEventResult(action="ignored", reason="concurrent_pairing_change")

        self.rate_limiter.reset(update.chat_id)
        logger.info(
            "Telegram group linked successfully household_id=%s update_id=%s",
            household.id,
            update.update_id,
        )

        # RF-02: Emit exactly one brief read-only confirmation on successful linking
        await self.outbound_port.send_message(update.chat_id, PAIRING_CONFIRMATION_MESSAGE)

        return TelegramChannelEventResult(action="linked", household_id=household.id)

    def _handle_chat_migration(
        self, update: IncomingMessagingUpdate, current: datetime
    ) -> TelegramChannelEventResult:
        assert update.migrate_to_chat_id is not None
        household = self.household_repo.get_by_messaging_chat(
            MessagingProvider.TELEGRAM, update.chat_id
        )
        if household is None:
            return TelegramChannelEventResult(action="ignored", reason="unlinked_chat_migration")

        # Prevent cross-tenant collision if new_external_chat_id already belongs to another household
        target_owner = self.household_repo.get_by_messaging_chat(
            MessagingProvider.TELEGRAM, update.migrate_to_chat_id
        )
        if target_owner is not None and target_owner.id != household.id:
            logger.warning(
                "Rejected Telegram chat migration due to existing link conflict update_id=%s",
                update.update_id,
            )
            return TelegramChannelEventResult(action="ignored", reason="migration_target_already_linked")

        household.migrate_messaging_chat(
            provider=MessagingProvider.TELEGRAM,
            new_external_chat_id=update.migrate_to_chat_id,
            now=current,
        )
        try:
            self.household_repo.save(household)
        except Exception as exc:
            exc_name = exc.__class__.__name__.lower()
            if "integrity" in exc_name or "unique" in exc_name:
                logger.warning(
                    "Telegram chat migration skipped on uniqueness conflict update_id=%s",
                    update.update_id,
                )
                return TelegramChannelEventResult(action="ignored", reason="migration_uniqueness_conflict")
            raise
        logger.info(
            "Telegram group migrated to supergroup household_id=%s update_id=%s",
            household.id,
            update.update_id,
        )
        return TelegramChannelEventResult(action="migrated", household_id=household.id)
