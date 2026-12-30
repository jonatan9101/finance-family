"""Unit tests for ManageTelegramChannelUseCase (RBAC, pairing code format/hash/TTL, pause, resume, unlink)."""

from datetime import datetime, timedelta, timezone
import re
import pytest
from backend.app.application.use_cases.channels.manage_telegram_channel_use_case import (
    ManageTelegramChannelUseCase,
    PAIRING_CODE_ALPHABET,
    hash_pairing_code,
)
from backend.app.application.use_cases.exceptions import (
    AdminRoleRequiredException,
    UnauthorizedHouseholdAccessException,
)
from backend.app.domain.household.household import Household
from backend.app.domain.shared.enums import HouseholdRole, MessagingProvider
from backend.app.domain.shared.exceptions import (
    ChannelAlreadyLinkedException,
    InvariantViolationException,
)
from backend.app.infrastructure.persistence.database import Database
from backend.app.infrastructure.persistence.sql_household_repository import SqlHouseholdRepository


def _setup():
    db = Database(":memory:")
    db.create_tables()
    hh_repo = SqlHouseholdRepository(db)
    hh = Household.create(name="Familia", creator_user_id="admin-1")
    hh.add_member("member-1", role=HouseholdRole.MEMBER)
    hh_repo.save(hh)
    uc = ManageTelegramChannelUseCase(hh_repo, bot_username="@mi_hogar_bot")
    return hh_repo, hh, uc


def test_member_can_view_status_but_cannot_manage_channel() -> None:
    _, hh, uc = _setup()

    status_member = uc.get_status(hh.id, "member-1")
    assert status_member.status == "disconnected"
    assert status_member.status_label == "Desconectado"
    assert status_member.can_manage is False
    assert status_member.bot_username == "mi_hogar_bot"

    status_admin = uc.get_status(hh.id, "admin-1")
    assert status_admin.can_manage is True

    with pytest.raises(UnauthorizedHouseholdAccessException):
        uc.get_status(hh.id, "outsider-99")

    with pytest.raises(AdminRoleRequiredException):
        uc.generate_pairing_code(hh.id, "member-1")
    with pytest.raises(AdminRoleRequiredException):
        uc.pause(hh.id, "member-1")
    with pytest.raises(AdminRoleRequiredException):
        uc.resume(hh.id, "member-1")
    with pytest.raises(AdminRoleRequiredException):
        uc.unlink(hh.id, "member-1")


def test_admin_pairing_code_generation_hash_storage_expiry_and_lifecycle() -> None:
    hh_repo, hh, uc = _setup()
    t0 = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)

    pairing = uc.generate_pairing_code(hh.id, "admin-1", now=t0)
    assert re.fullmatch(rf"FAM-[{PAIRING_CODE_ALPHABET}]{{8}}", pairing.code)
    assert pairing.command == f"/vincular {pairing.code}"
    assert pairing.expires_in_seconds == 600
    assert pairing.status == "pending_pairing"

    # Stored in DB only as SHA-256 hash, never plaintext
    persisted = hh_repo.get_by_id(hh.id)
    assert persisted is not None
    ch = persisted.get_messaging_channel(MessagingProvider.TELEGRAM)
    assert ch is not None
    assert ch.pairing_code_hash == hash_pairing_code(pairing.code)
    assert ch.pairing_code_hash != pairing.code

    # Status reflects pending_pairing while valid, and disconnected after expiry
    st_pending = uc.get_status(hh.id, "admin-1", now=t0 + timedelta(minutes=5))
    assert st_pending.status == "pending_pairing"
    st_expired = uc.get_status(hh.id, "admin-1", now=t0 + timedelta(minutes=11))
    assert st_expired.status == "disconnected"

    # Regenerating overwrites previous code hash
    pairing2 = uc.generate_pairing_code(hh.id, "admin-1", now=t0 + timedelta(minutes=1))
    assert pairing2.code != pairing.code
    assert hh_repo.get_by_pairing_code_hash(MessagingProvider.TELEGRAM, hash_pairing_code(pairing.code)) is None
    assert hh_repo.get_by_pairing_code_hash(MessagingProvider.TELEGRAM, hash_pairing_code(pairing2.code)) is not None

    # Complete pairing and test active -> paused -> active -> unlink
    persisted2 = hh_repo.get_by_id(hh.id)
    assert persisted2 is not None
    persisted2.complete_messaging_pairing(
        MessagingProvider.TELEGRAM,
        external_chat_id="-100123",
        external_chat_title="Familia Espinosa",
        now=t0 + timedelta(minutes=2),
    )
    hh_repo.save(persisted2)

    # Cannot generate new code while active
    with pytest.raises(ChannelAlreadyLinkedException):
        uc.generate_pairing_code(hh.id, "admin-1", now=t0 + timedelta(minutes=3))

    paused = uc.pause(hh.id, "admin-1", now=t0 + timedelta(minutes=4))
    assert paused.status == "paused"
    assert paused.status_label == "Pausado"

    # Cannot generate new code while paused
    with pytest.raises(ChannelAlreadyLinkedException):
        uc.generate_pairing_code(hh.id, "admin-1", now=t0 + timedelta(minutes=5))

    resumed = uc.resume(hh.id, "admin-1", now=t0 + timedelta(minutes=6))
    assert resumed.status == "active"
    assert resumed.status_label == "Escuchando mensajes e imágenes"
    assert resumed.chat_title == "Familia Espinosa"

    unlinked = uc.unlink(hh.id, "admin-1", now=t0 + timedelta(minutes=7))
    assert unlinked.status == "disconnected"
    assert unlinked.chat_title is None

    with pytest.raises(InvariantViolationException):
        uc.pause(hh.id, "admin-1", now=t0 + timedelta(minutes=8))
