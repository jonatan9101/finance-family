from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Optional
import uuid
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.enums import AccountStatus, AccountType
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass
class Account:
    """Family Account local entity encapsulated inside the Household Aggregate.

    Eric Evans DDD Rule:
    - Account is NOT an independent Aggregate Root.
    - All lifecycle mutations (creation, renaming, deactivation) MUST be performed
      exclusively through the Household Aggregate Root.
    - External aggregates (such as FinancialEntry) reference Account only by identity (account_id).
    """

    id: str
    household_id: str
    name: str
    account_type: AccountType = AccountType.SAVINGS
    currency: CurrencyCode = field(default_factory=CurrencyCode.cop)
    institution: Optional[str] = None
    last4: Optional[str] = None
    status: AccountStatus = AccountStatus.ACTIVE
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.household_id or not isinstance(self.household_id, str):
            raise InvariantViolationException("Account household_id must be a non-empty string.")
        if not self.name or not isinstance(self.name, str) or len(self.name.strip()) < 2:
            raise InvariantViolationException("Account name must have at least 2 characters.")
        if len(self.name.strip()) > 100:
            raise InvariantViolationException("Account name cannot exceed 100 characters.")
        object.__setattr__(self, "name", self.name.strip())

        if not isinstance(self.account_type, AccountType):
            raise InvariantViolationException(f"Invalid account_type: {self.account_type}")
        if not isinstance(self.currency, CurrencyCode):
            raise InvariantViolationException(f"Invalid currency: {self.currency}")
        if not isinstance(self.status, AccountStatus):
            raise InvariantViolationException(f"Invalid account status: {self.status}")

        if self.institution is not None:
            cleaned_inst = self.institution.strip()
            object.__setattr__(self, "institution", cleaned_inst or None)

        if self.last4 is not None:
            cleaned_last4 = self.last4.strip()
            if cleaned_last4:
                if not re.fullmatch(r"\d{4}", cleaned_last4):
                    raise InvariantViolationException("Account last4 must be exactly 4 digits.")
                object.__setattr__(self, "last4", cleaned_last4)
            else:
                object.__setattr__(self, "last4", None)

    def is_active(self) -> bool:
        return self.status == AccountStatus.ACTIVE
