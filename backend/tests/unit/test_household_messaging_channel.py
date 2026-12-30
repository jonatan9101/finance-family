"""Unit tests for DDD domain extensions: HouseholdRole, MessagingChannel, ImportBatch, SourceItem, SourceReference, and domain purity."""

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path
import pytest
from backend.app.domain.household.household import Household
from backend.app.domain.household.messaging_channel import MessagingChannel
from backend.app.domain.import_batch.import_batch import ImportBatch
from backend.app.domain.shared.enums import (
    HouseholdRole,
    ImportStatus,
    MessagingChannelStatus,
    MessagingProvider,
    SourceType,
)
from backend.app.domain.shared.exceptions import (
    ChannelAlreadyLinkedException,
    InvariantViolationException,
)
from backend.app.domain.shared.source_reference import SourceReference
from backend.app.domain.source_item.source_item import SourceItem


def test_messaging_provider_is_yagni_telegram_only() -> None:
    assert [p.value for p in MessagingProvider] == ["telegram"]


def test_messaging_channel_read_only_is_immutable() -> None:
    with pytest.raises(InvariantViolationException, match="read-only"):
        MessagingChannel(
            id="ch-1",
            household_id="hh-1",
            provider=MessagingProvider.TELEGRAM,
            read_only=False,
        )

    channel = MessagingChannel(
        id="ch-1",
        household_id="hh-1",
        provider=MessagingProvider.TELEGRAM,
    )
    assert channel.read_only is True
    with pytest.raises(InvariantViolationException, match="read-only"):
        channel.read_only = False


def test_household_roles_and_last_admin_invariant() -> None:
    hh = Household.create(name="Familia Espinosa", creator_user_id="admin-1")
    assert hh.is_member("admin-1") is True
    assert hh.is_admin("admin-1") is True
    assert hh.get_member_role("admin-1") == HouseholdRole.ADMIN
    assert hh.members == {"admin-1"}

    hh.add_member("member-1", role=HouseholdRole.MEMBER)
    assert hh.is_member("member-1") is True
    assert hh.is_admin("member-1") is False
    assert hh.get_member_role("member-1") == HouseholdRole.MEMBER

    # Cannot demote or remove the last admin
    with pytest.raises(InvariantViolationException, match="administrator"):
        hh.add_member("admin-1", role=HouseholdRole.MEMBER)
    with pytest.raises(InvariantViolationException, match="administrator"):
        hh.remove_member("admin-1")

    # Promoting a second admin allows demoting or removing the first admin
    hh.add_member("member-1", role=HouseholdRole.ADMIN)
    assert hh.is_admin("member-1") is True
    hh.add_member("admin-1", role=HouseholdRole.MEMBER)
    assert hh.is_admin("admin-1") is False
    hh.remove_member("admin-1")
    assert hh.members == {"member-1"}


def test_household_messaging_channel_full_lifecycle() -> None:
    hh = Household.create(name="Hogar Telegram", creator_user_id="admin-1")
    now = datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)

    # Rejects TTL > 10 minutes
    with pytest.raises(InvariantViolationException, match="10 minutes"):
        hh.request_messaging_pairing(
            MessagingProvider.TELEGRAM,
            pairing_code_hash="hash-too-long",
            expires_at=now + timedelta(minutes=11),
            now=now,
        )

    # Request pairing code (10 min TTL)
    ch = hh.request_messaging_pairing(
        MessagingProvider.TELEGRAM,
        pairing_code_hash="hash-1",
        expires_at=now + timedelta(minutes=10),
        now=now,
    )
    assert ch.status == MessagingChannelStatus.PENDING_PAIRING
    assert ch.pairing_code_hash == "hash-1"
    assert ch.read_only is True

    # Regenerating while pending overwrites previous hash
    ch2 = hh.request_messaging_pairing(
        MessagingProvider.TELEGRAM,
        pairing_code_hash="hash-2",
        expires_at=now + timedelta(minutes=10),
        now=now,
    )
    assert ch2.id == ch.id
    assert ch2.pairing_code_hash == "hash-2"

    # Expired pairing cannot complete
    with pytest.raises(InvariantViolationException, match="expirado"):
        hh.complete_messaging_pairing(
            MessagingProvider.TELEGRAM,
            external_chat_id="-10012345",
            external_chat_title="Familia",
            now=now + timedelta(minutes=10, seconds=1),
        )

    # Valid completion transitions to ACTIVE and clears hash/expiry atomically
    linked = hh.complete_messaging_pairing(
        MessagingProvider.TELEGRAM,
        external_chat_id="-10012345",
        external_chat_title="Familia",
        now=now + timedelta(minutes=2),
    )
    assert linked.status == MessagingChannelStatus.ACTIVE
    assert linked.is_listening() is True
    assert linked.external_chat_id == "-10012345"
    assert linked.external_chat_title == "Familia"
    assert linked.pairing_code_hash is None
    assert linked.pairing_expires_at is None
    assert linked.linked_at is not None

    # Attempting to pair while active raises ChannelAlreadyLinkedException
    with pytest.raises(ChannelAlreadyLinkedException):
        hh.request_messaging_pairing(
            MessagingProvider.TELEGRAM,
            pairing_code_hash="hash-3",
            expires_at=now + timedelta(minutes=10),
            now=now + timedelta(minutes=3),
        )

    # Migrate group -> supergroup chat_id
    migrated = hh.migrate_messaging_chat(MessagingProvider.TELEGRAM, "-100999888777", now=now + timedelta(minutes=4))
    assert migrated.external_chat_id == "-100999888777"
    assert migrated.status == MessagingChannelStatus.ACTIVE

    # Pause & resume
    paused = hh.pause_messaging_channel(MessagingProvider.TELEGRAM, now=now + timedelta(minutes=5))
    assert paused.status == MessagingChannelStatus.PAUSED
    assert paused.is_listening() is False

    # Still blocked from generating new pairing code while paused
    with pytest.raises(ChannelAlreadyLinkedException):
        hh.request_messaging_pairing(
            MessagingProvider.TELEGRAM,
            pairing_code_hash="hash-4",
            expires_at=now + timedelta(minutes=10),
            now=now + timedelta(minutes=6),
        )

    resumed = hh.resume_messaging_channel(MessagingProvider.TELEGRAM, now=now + timedelta(minutes=7))
    assert resumed.status == MessagingChannelStatus.ACTIVE

    # Unlink returns to disconnected and allows re-pairing later
    unlinked = hh.unlink_messaging_channel(MessagingProvider.TELEGRAM, now=now + timedelta(minutes=8))
    assert unlinked.status == MessagingChannelStatus.DISCONNECTED
    assert unlinked.external_chat_id is None
    assert unlinked.linked_at is None

    with pytest.raises(InvariantViolationException):
        hh.pause_messaging_channel(MessagingProvider.TELEGRAM, now=now + timedelta(minutes=9))


def test_import_batch_record_streamed_item_transitions() -> None:
    batch = ImportBatch.create("hh-1", SourceType.TELEGRAM_TEXT, "Grupo de Telegram · 2026-12-28")
    t1 = datetime(2026, 12, 28, 10, 0, tzinfo=timezone.utc)
    t2 = datetime(2026, 12, 28, 10, 5, tzinfo=timezone.utc)
    t3 = datetime(2026, 12, 28, 10, 10, tzinfo=timezone.utc)

    batch.record_streamed_item(succeeded=True, occurred_at=t1)
    assert batch.status == ImportStatus.COMPLETED
    assert batch.processing_started_at == t1
    assert batch.processing_completed_at == t1
    assert batch.total_items == 1
    assert batch.processed_items == 1

    # Recording a warning transitions and keeps COMPLETED_WITH_WARNINGS
    batch.record_streamed_item(succeeded=False, warning="Archivo excede 10 MB", occurred_at=t2)
    assert batch.status == ImportStatus.COMPLETED_WITH_WARNINGS
    assert batch.total_items == 2
    assert batch.processed_items == 1
    assert "Archivo excede 10 MB" in (batch.error_summary or "")

    # Subsequent succeeded item preserves COMPLETED_WITH_WARNINGS status
    batch.record_streamed_item(succeeded=True, occurred_at=t3)
    assert batch.status == ImportStatus.COMPLETED_WITH_WARNINGS
    assert batch.total_items == 3
    assert batch.processed_items == 2

    # Failed batch rejects record_streamed_item
    failed_batch = ImportBatch.create("hh-1", SourceType.TELEGRAM_TEXT, "Grupo de Telegram · 2026-12-27")
    failed_batch.mark_failed("Error fatal")
    with pytest.raises(InvariantViolationException, match="failed"):
        failed_batch.record_streamed_item(succeeded=True)


def test_source_item_and_source_reference_extensions() -> None:
    item = SourceItem(
        id="",
        household_id="hh-1",
        import_batch_id="batch-1",
        source_type=SourceType.TELEGRAM_IMAGE,
        original_text="Pago luz",
        sender="Carlos",
        external_message_id="telegram:-1001:42",
        media_group_id="mg-99",
    )
    assert item.external_message_id == "telegram:-1001:42"
    assert item.media_group_id == "mg-99"

    ref = SourceReference(
        source_item_id=item.id,
        original_text="Pago luz",
        storage_path="hh-1/receipts/foto.jpg",
        source_type=SourceType.TELEGRAM_IMAGE,
        sender="Carlos",
    )
    assert ref.source_type == SourceType.TELEGRAM_IMAGE
    assert ref.sender == "Carlos"


def test_domain_layer_purity_no_infrastructure_or_external_imports() -> None:
    domain_dir = Path(__file__).resolve().parents[2] / "app" / "domain"
    forbidden_prefixes = (
        "backend.app.application",
        "backend.app.infrastructure",
        "backend.app.api",
        "fastapi",
        "httpx",
        "psycopg",
        "pypdf",
        "jwt",
        "pydantic",
        "sqlite3",
    )
    for py_file in domain_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert not alias.name.startswith(forbidden_prefixes), (
                        f"Forbidden import '{alias.name}' in domain file {py_file}"
                    )
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert not node.module.startswith(forbidden_prefixes), (
                    f"Forbidden import-from '{node.module}' in domain file {py_file}"
                )
