from typing import Dict, List, Optional
import uuid
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.domain.household.account import Account
from backend.app.domain.household.household import Household
from backend.app.domain.household.messaging_channel import MessagingChannel
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.enums import (
    AccountStatus,
    AccountType,
    HouseholdRole,
    HouseholdStatus,
    MessagingChannelStatus,
    MessagingProvider,
)
from backend.app.infrastructure.persistence.database import (
    Database,
    is_valid_uuid,
    to_datetime,
    to_str,
)


class SqlHouseholdRepository(HouseholdRepository):
    """SQL implementation of HouseholdRepository enforcing multi-tenant boundaries (PostgreSQL & SQLite)."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, household: Household) -> None:
        with self.db.connect(write=True) as conn:
            conn.execute(
                self.db.adapt_query(
                    """
                    INSERT INTO households (id, name, status, default_currency, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(id) DO UPDATE SET
                        name = excluded.name,
                        status = excluded.status,
                        default_currency = excluded.default_currency,
                        updated_at = excluded.updated_at;
                    """
                ),
                (
                    household.id,
                    household.name,
                    household.status.value,
                    household.default_currency.code,
                    household.created_at.isoformat(),
                    household.updated_at.isoformat() if household.updated_at else None,
                ),
            )
            # Sync members with real HouseholdRole (upsert + prune removed members)
            for user_id, role in household.member_roles.items():
                conn.execute(
                    self.db.adapt_query(
                        """
                        INSERT INTO household_members (id, household_id, user_id, role, created_at)
                        VALUES (?, ?, ?, ?, ?)
                        ON CONFLICT (household_id, user_id) DO UPDATE SET
                            role = excluded.role;
                        """
                    ),
                    (
                        str(uuid.uuid4()),
                        household.id,
                        user_id,
                        role.value,
                        household.created_at.isoformat(),
                    ),
                )
            if household.member_roles:
                placeholders = ", ".join(["?"] * len(household.member_roles))
                conn.execute(
                    self.db.adapt_query(
                        f"DELETE FROM household_members WHERE household_id = ? AND user_id NOT IN ({placeholders});"
                    ),
                    (household.id, *household.member_roles.keys()),
                )

            # Sync encapsulated Account entities atomically with the Household Aggregate Root
            for account in household.accounts:
                conn.execute(
                    self.db.adapt_query(
                        """
                        INSERT INTO accounts (
                            id, household_id, name, account_type, currency,
                            institution, last4, status, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(id) DO UPDATE SET
                            name = excluded.name,
                            account_type = excluded.account_type,
                            currency = excluded.currency,
                            institution = excluded.institution,
                            last4 = excluded.last4,
                            status = excluded.status,
                            updated_at = excluded.updated_at;
                        """
                    ),
                    (
                        account.id,
                        household.id,
                        account.name,
                        account.account_type.value,
                        account.currency.code,
                        account.institution,
                        account.last4,
                        account.status.value,
                        account.created_at.isoformat(),
                        account.updated_at.isoformat() if account.updated_at else None,
                    ),
                )

            # Sync encapsulated MessagingChannel entities atomically with Household
            read_only_val = True if self.db.is_postgres else 1
            for channel in household.messaging_channels:
                conn.execute(
                    self.db.adapt_query(
                        """
                        INSERT INTO messaging_channels (
                            id, household_id, provider, status, read_only,
                            external_chat_id, external_chat_title,
                            pairing_code_hash, pairing_expires_at, linked_at,
                            created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT (household_id, provider) DO UPDATE SET
                            status = excluded.status,
                            external_chat_id = excluded.external_chat_id,
                            external_chat_title = excluded.external_chat_title,
                            pairing_code_hash = excluded.pairing_code_hash,
                            pairing_expires_at = excluded.pairing_expires_at,
                            linked_at = excluded.linked_at,
                            updated_at = excluded.updated_at;
                        """
                    ),
                    (
                        channel.id,
                        household.id,
                        channel.provider.value,
                        channel.status.value,
                        read_only_val,
                        channel.external_chat_id,
                        channel.external_chat_title,
                        channel.pairing_code_hash,
                        channel.pairing_expires_at.isoformat() if channel.pairing_expires_at else None,
                        channel.linked_at.isoformat() if channel.linked_at else None,
                        channel.created_at.isoformat(),
                        channel.updated_at.isoformat(),
                    ),
                )

    def get_by_id(self, household_id: str) -> Optional[Household]:
        if self.db.is_postgres and not is_valid_uuid(household_id):
            return None

        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query("SELECT * FROM households WHERE id = ?;"),
                (household_id,),
            ).fetchone()
            if not row:
                return None

            member_rows = conn.execute(
                self.db.adapt_query(
                    "SELECT user_id, role FROM household_members WHERE household_id = ?;"
                ),
                (household_id,),
            ).fetchall()

            account_rows = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM accounts WHERE household_id = ? ORDER BY created_at ASC;"
                ),
                (household_id,),
            ).fetchall()

            channel_rows = conn.execute(
                self.db.adapt_query(
                    "SELECT * FROM messaging_channels WHERE household_id = ? ORDER BY created_at ASC;"
                ),
                (household_id,),
            ).fetchall()

        member_roles: Dict[str, HouseholdRole] = {}
        for r in member_rows:
            row_keys = r.keys() if hasattr(r, "keys") else []
            raw_role = r["role"] if "role" in row_keys and r["role"] else HouseholdRole.MEMBER.value
            member_roles[str(r["user_id"])] = HouseholdRole(raw_role)

        accounts = [
            Account(
                id=str(a["id"]),
                household_id=str(a["household_id"]),
                name=a["name"],
                account_type=AccountType(a["account_type"]),
                currency=CurrencyCode(a["currency"]),
                institution=a["institution"],
                last4=a["last4"],
                status=AccountStatus(a["status"]),
                created_at=to_datetime(a["created_at"]),  # type: ignore[arg-type]
                updated_at=to_datetime(a["updated_at"]),
            )
            for a in account_rows
        ]

        channels = [
            MessagingChannel(
                id=str(c["id"]),
                household_id=str(c["household_id"]),
                provider=MessagingProvider(c["provider"]),
                status=MessagingChannelStatus(c["status"]),
                read_only=bool(c["read_only"]),
                external_chat_id=to_str(c["external_chat_id"]),
                external_chat_title=c["external_chat_title"],
                pairing_code_hash=c["pairing_code_hash"],
                pairing_expires_at=to_datetime(c["pairing_expires_at"]),
                linked_at=to_datetime(c["linked_at"]),
                created_at=to_datetime(c["created_at"]),  # type: ignore[arg-type]
                updated_at=to_datetime(c["updated_at"]),  # type: ignore[arg-type]
            )
            for c in channel_rows
        ]

        household = Household(
            id=str(row["id"]),
            name=row["name"],
            status=HouseholdStatus(row["status"]),
            default_currency=CurrencyCode(row["default_currency"]),
            member_roles=member_roles,
            accounts=accounts,
            messaging_channels=channels,
            created_at=to_datetime(row["created_at"]),  # type: ignore[arg-type]
            updated_at=to_datetime(row["updated_at"]),
        )

        # Seamless backfill for pre-existing households created before family accounts existed
        if not household.accounts and household.status == HouseholdStatus.ACTIVE:
            household.add_account(name="Cuenta Principal", account_type=AccountType.SAVINGS)
            self.save(household)

        return household

    def list_for_user(self, user_id: str) -> List[Household]:
        if self.db.is_postgres and not is_valid_uuid(user_id):
            return []

        with self.db.connect() as conn:
            rows = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT h.id FROM households h
                    JOIN household_members m ON h.id = m.household_id
                    WHERE m.user_id = ?;
                    """
                ),
                (user_id,),
            ).fetchall()

        result: List[Household] = []
        for row in rows:
            hh = self.get_by_id(str(row["id"]))
            if hh:
                result.append(hh)
        return result

    def get_by_messaging_chat(
        self, provider: MessagingProvider, external_chat_id: str
    ) -> Optional[Household]:
        cleaned = (external_chat_id or "").strip()
        if not cleaned:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT household_id
                    FROM messaging_channels
                    WHERE provider = ?
                      AND external_chat_id = ?
                      AND status IN ('active', 'paused')
                    LIMIT 1;
                    """
                ),
                (provider.value, cleaned),
            ).fetchone()
        if not row:
            return None
        return self.get_by_id(str(row["household_id"]))

    def get_by_pairing_code_hash(
        self, provider: MessagingProvider, pairing_code_hash: str
    ) -> Optional[Household]:
        cleaned = (pairing_code_hash or "").strip()
        if not cleaned:
            return None
        with self.db.connect() as conn:
            row = conn.execute(
                self.db.adapt_query(
                    """
                    SELECT household_id
                    FROM messaging_channels
                    WHERE provider = ?
                      AND pairing_code_hash = ?
                      AND status = 'pending_pairing'
                    LIMIT 1;
                    """
                ),
                (provider.value, cleaned),
            ).fetchone()
        if not row:
            return None
        return self.get_by_id(str(row["household_id"]))

    def complete_messaging_pairing_atomic(
        self,
        household: Household,
        provider: MessagingProvider,
        expected_pairing_code_hash: str,
    ) -> bool:
        channel = household.get_messaging_channel(provider)
        if channel is None or channel.status != MessagingChannelStatus.ACTIVE or not channel.external_chat_id:
            return False

        try:
            with self.db.connect(write=True) as conn:
                cursor = conn.execute(
                    self.db.adapt_query(
                        """
                        UPDATE messaging_channels
                        SET status = ?,
                            external_chat_id = ?,
                            external_chat_title = ?,
                            pairing_code_hash = NULL,
                            pairing_expires_at = NULL,
                            linked_at = ?,
                            updated_at = ?
                        WHERE household_id = ?
                          AND provider = ?
                          AND status = 'pending_pairing'
                          AND pairing_code_hash = ?;
                        """
                    ),
                    (
                        channel.status.value,
                        channel.external_chat_id,
                        channel.external_chat_title,
                        channel.linked_at.isoformat() if channel.linked_at else None,
                        channel.updated_at.isoformat(),
                        household.id,
                        provider.value,
                        expected_pairing_code_hash,
                    ),
                )
                return bool(cursor.rowcount == 1)
        except Exception as exc:
            exc_name = exc.__class__.__name__.lower()
            if "integrity" in exc_name or "unique" in exc_name:
                return False
            raise
