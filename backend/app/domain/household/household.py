from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import List, Optional, Set
import uuid
from backend.app.domain.household.account import Account
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.enums import AccountStatus, AccountType, HouseholdStatus
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass
class Household:
    """Household Aggregate Root.
    
    Represents the family unit and serves as the strict security boundary.
    Owns and encapsulates family Account entities (Eric Evans Aggregate Root pattern).
    All financial entries, sources, batches, and chunks belong to a Household.
    """

    id: str
    name: str
    status: HouseholdStatus = HouseholdStatus.ACTIVE
    default_currency: CurrencyCode = field(default_factory=CurrencyCode.cop)
    members: Set[str] = field(default_factory=set)
    accounts: List[Account] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.name or not isinstance(self.name, str) or not self.name.strip():
            raise InvariantViolationException("Household name must be a non-empty string.")
        object.__setattr__(self, "name", self.name.strip())

    @classmethod
    def create(cls, name: str, creator_user_id: str, default_currency: str = "COP") -> "Household":
        household_id = str(uuid.uuid4())
        currency_vo = CurrencyCode(default_currency)
        now = datetime.now(timezone.utc)
        default_account = Account(
            id=str(uuid.uuid4()),
            household_id=household_id,
            name="Cuenta Principal",
            account_type=AccountType.SAVINGS,
            currency=currency_vo,
            status=AccountStatus.ACTIVE,
            created_at=now,
        )
        household = cls(
            id=household_id,
            name=name,
            status=HouseholdStatus.ACTIVE,
            default_currency=currency_vo,
            members={creator_user_id},
            accounts=[default_account],
            created_at=now,
        )
        return household

    def add_member(self, user_id: str) -> None:
        if not user_id or not isinstance(user_id, str):
            raise InvariantViolationException("User ID must be a non-empty string.")
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException("Cannot add members to an inactive household.")
        self.members.add(user_id)
        self.updated_at = datetime.now(timezone.utc)

    def remove_member(self, user_id: str) -> None:
        if user_id not in self.members:
            raise InvariantViolationException(f"User {user_id} is not a member of household {self.id}.")
        if len(self.members) <= 1:
            raise InvariantViolationException("Cannot remove the last member of a household.")
        self.members.remove(user_id)
        self.updated_at = datetime.now(timezone.utc)

    def is_member(self, user_id: str) -> bool:
        return user_id in self.members

    def deactivate(self) -> None:
        if self.status == HouseholdStatus.INACTIVE:
            raise InvariantViolationException("Household is already inactive.")
        self.status = HouseholdStatus.INACTIVE
        self.updated_at = datetime.now(timezone.utc)

    def activate(self) -> None:
        if self.status == HouseholdStatus.ACTIVE:
            raise InvariantViolationException("Household is already active.")
        self.status = HouseholdStatus.ACTIVE
        self.updated_at = datetime.now(timezone.utc)

    # ---------------------------------------------------------
    # Account Management (Exclusive Aggregate Root Entry Point)
    # ---------------------------------------------------------
    def add_account(
        self,
        name: str,
        account_type: AccountType = AccountType.SAVINGS,
        currency: Optional[str] = None,
        institution: Optional[str] = None,
        last4: Optional[str] = None,
    ) -> Account:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException("Cannot add accounts to an inactive household.")
        cleaned_name = (name or "").strip()
        if any(a.is_active() and a.name.lower() == cleaned_name.lower() for a in self.accounts):
            raise InvariantViolationException(
                f"An active account named '{cleaned_name}' already exists in this household."
            )
        currency_vo = CurrencyCode(currency) if currency else self.default_currency
        account = Account(
            id=str(uuid.uuid4()),
            household_id=self.id,
            name=cleaned_name,
            account_type=account_type,
            currency=currency_vo,
            institution=institution,
            last4=last4,
            status=AccountStatus.ACTIVE,
            created_at=datetime.now(timezone.utc),
        )
        self.accounts.append(account)
        self.updated_at = datetime.now(timezone.utc)
        return account

    def rename_account(self, account_id: str, new_name: str) -> Account:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException("Cannot modify accounts in an inactive household.")
        account = self.require_active_account(account_id)
        cleaned = (new_name or "").strip()
        if len(cleaned) < 2 or len(cleaned) > 100:
            raise InvariantViolationException("Account name must be between 2 and 100 characters.")
        if any(a.id != account_id and a.is_active() and a.name.lower() == cleaned.lower() for a in self.accounts):
            raise InvariantViolationException(
                f"An active account named '{cleaned}' already exists in this household."
            )
        account.name = cleaned
        account.updated_at = datetime.now(timezone.utc)
        self.updated_at = account.updated_at
        return account

    def deactivate_account(self, account_id: str) -> Account:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException("Cannot deactivate accounts in an inactive household.")
        account = self.require_active_account(account_id)
        active_accounts = [a for a in self.accounts if a.is_active()]
        if len(active_accounts) <= 1:
            raise InvariantViolationException(
                "A household must keep at least one active account."
            )
        account.status = AccountStatus.INACTIVE
        account.updated_at = datetime.now(timezone.utc)
        self.updated_at = account.updated_at
        return account

    def get_account(self, account_id: str) -> Optional[Account]:
        for account in self.accounts:
            if account.id == account_id:
                return account
        return None

    def require_active_account(self, account_id: str) -> Account:
        if not account_id or not isinstance(account_id, str):
            raise InvariantViolationException("A valid account_id is required.")
        account = self.get_account(account_id)
        if not account:
            raise InvariantViolationException(
                f"Account '{account_id}' does not belong to household '{self.id}'."
            )
        if not account.is_active():
            raise InvariantViolationException(
                f"Account '{account.name}' is inactive and cannot receive movements."
            )
        return account

    def get_default_account(self) -> Optional[Account]:
        for account in self.accounts:
            if account.is_active():
                return account
        return None

    def list_accounts(self, active_only: bool = False) -> List[Account]:
        if active_only:
            return [a for a in self.accounts if a.is_active()]
        return list(self.accounts)

    def find_account_by_last4(self, last4: str) -> Optional[Account]:
        cleaned = (last4 or "").strip()
        for account in self.accounts:
            if account.is_active() and account.last4 == cleaned:
                return account
        return None

    def match_account_from_text(self, text: str) -> Optional[Account]:
        """Suggests an active household account from receipt OCR or WhatsApp text.

        Priority:
        1. Last-4 digits in the origin account section (e.g. 'Producto origen', '¿De dónde salió?',
           '*7880', '+3408', '**** 7880').
        2. Masked last-4 digits anywhere in text matching a registered account.
        3. Active account name or institution mentioned in text (word-boundary match, longest first).
        """
        if not text or not isinstance(text, str):
            return None

        active = [a for a in self.accounts if a.is_active()]
        if not active:
            return None

        lower = text.lower()

        # 1. Focus on origin account section if present (avoids matching destination account numbers)
        origin_section = ""
        for marker in ("producto origen", "¿de dónde salió", "de donde salio", "cuenta origen", "desde cuenta"):
            pos = lower.find(marker)
            if pos != -1:
                origin_section = text[pos : pos + 200]
                break

        search_zones = [origin_section, text] if origin_section else [text]
        for zone in search_zones:
            # Matches *7880, +3408 (OCR of *), **** 7880, •••• 7880
            for m in re.finditer(r"(?:[\*\+•xX]{1,4}\s*)(\d{4})\b", zone):
                acc = self.find_account_by_last4(m.group(1))
                if acc:
                    return acc
            if zone is origin_section:
                for m in re.finditer(r"\b(\d{4})\b", zone):
                    acc = self.find_account_by_last4(m.group(1))
                    if acc:
                        return acc

        # 2. Match by account name or institution (preferring longest/most specific names first)
        # Avoid matching generic destination words when a receipt explicitly has an origin section
        text_for_name = origin_section.lower() if origin_section else lower
        for acc in sorted(active, key=lambda a: len(a.name), reverse=True):
            if acc.name.lower() == "cuenta principal":
                continue
            if re.search(rf"\b{re.escape(acc.name.lower())}\b", text_for_name):
                return acc
        for acc in sorted(active, key=lambda a: len(a.institution or ""), reverse=True):
            if acc.institution and re.search(rf"\b{re.escape(acc.institution.lower())}\b", text_for_name):
                return acc

        return None
