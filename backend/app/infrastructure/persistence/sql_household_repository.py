from datetime import datetime
import json
from typing import List, Optional
import uuid
from backend.app.application.ports.repositories.household_repository import HouseholdRepository
from backend.app.domain.household.account import Account
from backend.app.domain.household.household import Household
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.enums import AccountStatus, AccountType, HouseholdStatus
from backend.app.infrastructure.persistence.database import Database


class SqlHouseholdRepository(HouseholdRepository):
    """SQL implementation of HouseholdRepository enforcing multi-tenant boundaries."""

    def __init__(self, db: Database) -> None:
        self.db = db

    def save(self, household: Household) -> None:
        conn = self.db.get_connection()
        with conn:
            conn.execute(
                """
                INSERT INTO households (id, name, status, default_currency, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    name = excluded.name,
                    status = excluded.status,
                    default_currency = excluded.default_currency,
                    updated_at = excluded.updated_at;
                """,
                (
                    household.id,
                    household.name,
                    household.status.value,
                    household.default_currency.code,
                    household.created_at.isoformat(),
                    household.updated_at.isoformat() if household.updated_at else None,
                ),
            )
            # Sync members
            for user_id in household.members:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO household_members (id, household_id, user_id, role, created_at)
                    VALUES (?, ?, ?, 'member', ?);
                    """,
                    (str(uuid.uuid4()), household.id, user_id, household.created_at.isoformat()),
                )
            # Sync encapsulated Account entities atomically with the Household Aggregate Root
            for account in household.accounts:
                conn.execute(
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
                    """,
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

    def get_by_id(self, household_id: str) -> Optional[Household]:
        conn = self.db.get_connection()
        row = conn.execute("SELECT * FROM households WHERE id = ?;", (household_id,)).fetchone()
        if not row:
            return None

        member_rows = conn.execute(
            "SELECT user_id FROM household_members WHERE household_id = ?;", (household_id,)
        ).fetchall()
        members = {r["user_id"] for r in member_rows}

        account_rows = conn.execute(
            "SELECT * FROM accounts WHERE household_id = ? ORDER BY created_at ASC;", (household_id,)
        ).fetchall()
        accounts = [
            Account(
                id=a["id"],
                household_id=a["household_id"],
                name=a["name"],
                account_type=AccountType(a["account_type"]),
                currency=CurrencyCode(a["currency"]),
                institution=a["institution"],
                last4=a["last4"],
                status=AccountStatus(a["status"]),
                created_at=datetime.fromisoformat(a["created_at"]),
                updated_at=datetime.fromisoformat(a["updated_at"]) if a["updated_at"] else None,
            )
            for a in account_rows
        ]

        household = Household(
            id=row["id"],
            name=row["name"],
            status=HouseholdStatus(row["status"]),
            default_currency=CurrencyCode(row["default_currency"]),
            members=members,
            accounts=accounts,
            created_at=datetime.fromisoformat(row["created_at"]),
            updated_at=datetime.fromisoformat(row["updated_at"]) if row["updated_at"] else None,
        )

        # Seamless backfill for pre-existing households created before family accounts existed
        if not household.accounts and household.status == HouseholdStatus.ACTIVE:
            household.add_account(name="Cuenta Principal", account_type=AccountType.SAVINGS)
            self.save(household)

        return household

    def list_for_user(self, user_id: str) -> List[Household]:
        conn = self.db.get_connection()
        rows = conn.execute(
            """
            SELECT h.* FROM households h
            JOIN household_members m ON h.id = m.household_id
            WHERE m.user_id = ?;
            """,
            (user_id,),
        ).fetchall()
        result: List[Household] = []
        for r in rows:
            h = self.get_by_id(r["id"])
            if h:
                result.append(h)
        return result
