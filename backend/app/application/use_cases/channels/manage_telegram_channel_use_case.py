from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Optional
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.application.use_cases.exceptions import (
    AdminRoleRequiredException,
    HouseholdNotFoundException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import MessagingChannelStatus, MessagingProvider


PAIRING_CODE_PREFIX = "FAM"
PAIRING_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # Base32 without ambiguous 0/O/1/I/L
PAIRING_CODE_LENGTH = 8  # >39 bits of entropy against distributed guessing
PAIRING_TTL_SECONDS = 600  # 10 minutes

CHANNEL_STATUS_LABELS = {
    MessagingChannelStatus.DISCONNECTED.value: "Desconectado",
    MessagingChannelStatus.PENDING_PAIRING.value: "Esperando conexión",
    MessagingChannelStatus.ACTIVE.value: "Escuchando mensajes e imágenes",
    MessagingChannelStatus.PAUSED.value: "Pausado",
}


def generate_raw_pairing_code() -> str:
    """Generates a human-readable high-entropy single-use code (FAM-XXXXXX, >30 bits)."""
    suffix = "".join(secrets.choice(PAIRING_CODE_ALPHABET) for _ in range(PAIRING_CODE_LENGTH))
    return f"{PAIRING_CODE_PREFIX}-{suffix}"


def normalize_pairing_code(raw_code: str) -> str:
    return (raw_code or "").strip().upper()


def hash_pairing_code(raw_code: str) -> str:
    normalized = normalize_pairing_code(raw_code)
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class TelegramChannelStatusDTO:
    provider: str
    status: str
    status_label: str
    chat_title: Optional[str]
    linked_at: Optional[datetime]
    pairing_expires_at: Optional[datetime]
    bot_username: Optional[str]
    can_manage: bool


@dataclass(frozen=True)
class TelegramPairingCodeDTO:
    code: str
    command: str
    expires_at: datetime
    expires_in_seconds: int
    bot_username: Optional[str]
    status: str


class ManageTelegramChannelUseCase:
    """Use case for viewing and administering a household's read-only Telegram group connection."""

    def __init__(
        self,
        household_repo: HouseholdRepository,
        bot_username: Optional[str] = None,
    ) -> None:
        self.household_repo = household_repo
        self.bot_username = (bot_username or "").strip().lstrip("@") or None

    def get_status(
        self,
        household_id: str,
        user_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramChannelStatusDTO:
        household = self._require_member(household_id, user_id)
        return self._build_status_dto(household, user_id, now=now)

    def generate_pairing_code(
        self,
        household_id: str,
        user_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramPairingCodeDTO:
        household = self._require_admin(household_id, user_id)
        current = now or datetime.now(timezone.utc)
        expires_at = current + timedelta(seconds=PAIRING_TTL_SECONDS)

        raw_code = generate_raw_pairing_code()
        code_hash = hash_pairing_code(raw_code)

        household.request_messaging_pairing(
            provider=MessagingProvider.TELEGRAM,
            pairing_code_hash=code_hash,
            expires_at=expires_at,
            now=current,
        )
        self.household_repo.save(household)

        return TelegramPairingCodeDTO(
            code=raw_code,
            command=f"/vincular {raw_code}",
            expires_at=expires_at,
            expires_in_seconds=PAIRING_TTL_SECONDS,
            bot_username=self.bot_username,
            status=MessagingChannelStatus.PENDING_PAIRING.value,
        )

    def pause(
        self,
        household_id: str,
        user_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramChannelStatusDTO:
        household = self._require_admin(household_id, user_id)
        household.pause_messaging_channel(MessagingProvider.TELEGRAM, now=now)
        self.household_repo.save(household)
        return self._build_status_dto(household, user_id, now=now)

    def resume(
        self,
        household_id: str,
        user_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramChannelStatusDTO:
        household = self._require_admin(household_id, user_id)
        household.resume_messaging_channel(MessagingProvider.TELEGRAM, now=now)
        self.household_repo.save(household)
        return self._build_status_dto(household, user_id, now=now)

    def unlink(
        self,
        household_id: str,
        user_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramChannelStatusDTO:
        household = self._require_admin(household_id, user_id)
        household.unlink_messaging_channel(MessagingProvider.TELEGRAM, now=now)
        self.household_repo.save(household)
        return self._build_status_dto(household, user_id, now=now)

    def _require_member(self, household_id: str, user_id: str) -> Household:
        household = self.household_repo.get_by_id(household_id)
        if not household:
            raise HouseholdNotFoundException(f"Household {household_id} not found")
        if not household.is_member(user_id):
            raise UnauthorizedHouseholdAccessException(
                "No tienes permiso para acceder a este hogar."
            )
        return household

    def _require_admin(self, household_id: str, user_id: str) -> Household:
        household = self._require_member(household_id, user_id)
        if not household.is_admin(user_id):
            raise AdminRoleRequiredException(
                "Solo el administrador del hogar puede gestionar la conexión del grupo."
            )
        return household

    def _build_status_dto(
        self,
        household: Household,
        user_id: str,
        *,
        now: Optional[datetime] = None,
    ) -> TelegramChannelStatusDTO:
        channel = household.get_messaging_channel(MessagingProvider.TELEGRAM)
        can_manage = household.is_admin(user_id)

        if channel is None:
            status_val = MessagingChannelStatus.DISCONNECTED.value
            return TelegramChannelStatusDTO(
                provider=MessagingProvider.TELEGRAM.value,
                status=status_val,
                status_label=CHANNEL_STATUS_LABELS[status_val],
                chat_title=None,
                linked_at=None,
                pairing_expires_at=None,
                bot_username=self.bot_username,
                can_manage=can_manage,
            )

        effective_status = channel.status
        pairing_expires = channel.pairing_expires_at
        if effective_status == MessagingChannelStatus.PENDING_PAIRING and channel.is_pairing_expired(now):
            effective_status = MessagingChannelStatus.DISCONNECTED
            pairing_expires = None

        return TelegramChannelStatusDTO(
            provider=channel.provider.value,
            status=effective_status.value,
            status_label=CHANNEL_STATUS_LABELS[effective_status.value],
            chat_title=channel.external_chat_title if effective_status in (MessagingChannelStatus.ACTIVE, MessagingChannelStatus.PAUSED) else None,
            linked_at=channel.linked_at if effective_status in (MessagingChannelStatus.ACTIVE, MessagingChannelStatus.PAUSED) else None,
            pairing_expires_at=pairing_expires if effective_status == MessagingChannelStatus.PENDING_PAIRING else None,
            bot_username=self.bot_username,
            can_manage=can_manage,
        )
