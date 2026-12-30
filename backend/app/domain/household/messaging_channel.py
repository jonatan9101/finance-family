from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
import uuid
from backend.app.domain.shared.enums import MessagingChannelStatus, MessagingProvider
from backend.app.domain.shared.exceptions import (
    ChannelAlreadyLinkedException,
    InvariantViolationException,
)


MAX_PAIRING_TTL = timedelta(minutes=10)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass
class MessagingChannel:
    """Local entity encapsulated inside the Household Aggregate Root (Eric Evans DDD rule).

    Represents a strictly read-only passive messaging channel (e.g. a Telegram family group).
    All lifecycle mutations must be invoked through the Household Aggregate Root.
    """

    id: str
    household_id: str
    provider: MessagingProvider
    status: MessagingChannelStatus = MessagingChannelStatus.DISCONNECTED
    read_only: bool = True
    external_chat_id: Optional[str] = None
    external_chat_title: Optional[str] = None
    pairing_code_hash: Optional[str] = None
    pairing_expires_at: Optional[datetime] = None
    linked_at: Optional[datetime] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "read_only" and value is not True:
            raise InvariantViolationException("MessagingChannel must always remain read-only.")
        super().__setattr__(name, value)

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.household_id or not isinstance(self.household_id, str):
            raise InvariantViolationException("MessagingChannel requires a valid household_id.")
        if not isinstance(self.provider, MessagingProvider):
            raise InvariantViolationException("MessagingChannel requires a valid MessagingProvider.")
        if not isinstance(self.status, MessagingChannelStatus):
            raise InvariantViolationException("MessagingChannel requires a valid MessagingChannelStatus.")
        if self.read_only is not True:
            raise InvariantViolationException("MessagingChannel must always remain read-only.")

    def is_listening(self) -> bool:
        return (
            self.status == MessagingChannelStatus.ACTIVE
            and self.external_chat_id is not None
            and bool(self.external_chat_id.strip())
        )

    def is_pairing_expired(self, now: Optional[datetime] = None) -> bool:
        if self.status != MessagingChannelStatus.PENDING_PAIRING:
            return False
        if self.pairing_expires_at is None:
            return True
        current = _ensure_utc(now or datetime.now(timezone.utc))
        return current > _ensure_utc(self.pairing_expires_at)

    def start_pairing(
        self,
        pairing_code_hash: str,
        expires_at: datetime,
        now: Optional[datetime] = None,
    ) -> None:
        if self.status in (MessagingChannelStatus.ACTIVE, MessagingChannelStatus.PAUSED):
            raise ChannelAlreadyLinkedException(
                "Ya tienes un grupo conectado. Desvincúlalo primero para conectar otro."
            )
        cleaned_hash = (pairing_code_hash or "").strip()
        if not cleaned_hash:
            raise InvariantViolationException("pairing_code_hash must be a non-empty string.")
        current = _ensure_utc(now or datetime.now(timezone.utc))
        exp_utc = _ensure_utc(expires_at)
        ttl = exp_utc - current
        if ttl <= timedelta(0) or ttl > MAX_PAIRING_TTL:
            raise InvariantViolationException(
                "Pairing code expiration must be strictly positive and at most 10 minutes."
            )

        self.status = MessagingChannelStatus.PENDING_PAIRING
        self.pairing_code_hash = cleaned_hash
        self.pairing_expires_at = exp_utc
        self.external_chat_id = None
        self.external_chat_title = None
        self.linked_at = None
        self.updated_at = current

    def complete_pairing(
        self,
        external_chat_id: str,
        external_chat_title: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> None:
        if self.status != MessagingChannelStatus.PENDING_PAIRING or not self.pairing_code_hash:
            raise InvariantViolationException(
                "Cannot complete pairing when the channel is not pending pairing."
            )
        current = _ensure_utc(now or datetime.now(timezone.utc))
        if self.pairing_expires_at is None or current > _ensure_utc(self.pairing_expires_at):
            raise InvariantViolationException("El código de vinculación ha expirado.")
        cleaned_chat_id = (external_chat_id or "").strip()
        if not cleaned_chat_id:
            raise InvariantViolationException("external_chat_id must be a non-empty string.")

        self.status = MessagingChannelStatus.ACTIVE
        self.external_chat_id = cleaned_chat_id
        self.external_chat_title = (external_chat_title or "").strip() or None
        self.pairing_code_hash = None
        self.pairing_expires_at = None
        self.linked_at = current
        self.updated_at = current

    def pause(self, now: Optional[datetime] = None) -> None:
        if self.status != MessagingChannelStatus.ACTIVE:
            raise InvariantViolationException(
                "Solo puedes pausar la escucha cuando el grupo está activo."
            )
        self.status = MessagingChannelStatus.PAUSED
        self.updated_at = _ensure_utc(now or datetime.now(timezone.utc))

    def resume(self, now: Optional[datetime] = None) -> None:
        if self.status != MessagingChannelStatus.PAUSED:
            raise InvariantViolationException(
                "Solo puedes reanudar la escucha cuando el grupo está pausado."
            )
        self.status = MessagingChannelStatus.ACTIVE
        self.updated_at = _ensure_utc(now or datetime.now(timezone.utc))

    def unlink(self, now: Optional[datetime] = None) -> None:
        if self.status == MessagingChannelStatus.DISCONNECTED:
            raise InvariantViolationException("No hay ningún grupo conectado para desvincular.")
        self.status = MessagingChannelStatus.DISCONNECTED
        self.external_chat_id = None
        self.external_chat_title = None
        self.pairing_code_hash = None
        self.pairing_expires_at = None
        self.linked_at = None
        self.updated_at = _ensure_utc(now or datetime.now(timezone.utc))

    def migrate_chat(self, new_external_chat_id: str, now: Optional[datetime] = None) -> None:
        if self.status not in (MessagingChannelStatus.ACTIVE, MessagingChannelStatus.PAUSED):
            raise InvariantViolationException(
                "Cannot migrate chat_id for a channel that is not linked."
            )
        cleaned = (new_external_chat_id or "").strip()
        if not cleaned:
            raise InvariantViolationException("new_external_chat_id must be a non-empty string.")
        self.external_chat_id = cleaned
        self.updated_at = _ensure_utc(now or datetime.now(timezone.utc))
