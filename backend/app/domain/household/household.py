from dataclasses import dataclass, field
from datetime import datetime, timezone
import re
from typing import Dict, List, Optional, Set
import uuid
from backend.app.domain.household.account import Account
from backend.app.domain.household.messaging_channel import MessagingChannel
from backend.app.domain.shared.currency import CurrencyCode
from backend.app.domain.shared.enums import (
    AccountStatus,
    AccountType,
    HouseholdRole,
    HouseholdStatus,
    MessagingProvider,
)
from backend.app.domain.shared.exceptions import InvariantViolationException


@dataclass(init=False)
class Household:
    """Household Aggregate Root.

    Represents the family unit and serves as the strict security boundary.
    Owns and encapsulates family Account and MessagingChannel entities
    (Eric Evans Aggregate Root pattern).
    All financial entries, sources, batches, and chunks belong to a Household.
    """

    id: str
    name: str
    status: HouseholdStatus = HouseholdStatus.ACTIVE
    default_currency: CurrencyCode = field(default_factory=CurrencyCode.cop)
    member_roles: Dict[str, HouseholdRole] = field(default_factory=dict)
    accounts: List[Account] = field(default_factory=list)
    messaging_channels: List[MessagingChannel] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: Optional[datetime] = None

    def __init__(
        self,
        id: str,
        name: str,
        status: HouseholdStatus = HouseholdStatus.ACTIVE,
        default_currency: Optional[CurrencyCode] = None,
        members: Optional[Set[str]] = None,
        member_roles: Optional[Dict[str, HouseholdRole]] = None,
        accounts: Optional[List[Account]] = None,
        messaging_channels: Optional[List[MessagingChannel]] = None,
        created_at: Optional[datetime] = None,
        updated_at: Optional[datetime] = None,
    ) -> None:
        self.id = id or str(uuid.uuid4())
        if not name or not isinstance(name, str) or not name.strip():
            raise InvariantViolationException("Household name must be a non-empty string.")
        self.name = name.strip()
        self.status = status
        self.default_currency = default_currency or CurrencyCode.cop()

        roles_map: Dict[str, HouseholdRole] = {}
        if member_roles:
            for uid, role in member_roles.items():
                roles_map[uid] = role if isinstance(role, HouseholdRole) else HouseholdRole(str(role))
        if members:
            for uid in members:
                if uid not in roles_map:
                    roles_map[uid] = HouseholdRole.MEMBER
        self.member_roles = roles_map

        self.accounts = list(accounts) if accounts is not None else []
        self.messaging_channels = list(messaging_channels) if messaging_channels is not None else []
        self.created_at = created_at or datetime.now(timezone.utc)
        self.updated_at = updated_at

    @property
    def members(self) -> Set[str]:
        """Read-only snapshot view of member user IDs (preserves backward compatibility)."""
        return set(self.member_roles.keys())

    @classmethod
    def create(cls, name: str, creator_user_id: str, default_currency: str = "COP") -> "Household":
        if not creator_user_id or not isinstance(creator_user_id, str) or not creator_user_id.strip():
            raise InvariantViolationException("creator_user_id must be a non-empty string.")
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
            member_roles={creator_user_id.strip(): HouseholdRole.ADMIN},
            accounts=[default_account],
            messaging_channels=[],
            created_at=now,
        )
        return household

    def add_member(self, user_id: str, role: Optional[HouseholdRole] = None) -> None:
        if not user_id or not isinstance(user_id, str) or not user_id.strip():
            raise InvariantViolationException("User ID must be a non-empty string.")
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException("Cannot add members to an inactive household.")
        cleaned_user_id = user_id.strip()
        current_role = self.member_roles.get(cleaned_user_id)

        if role is None:
            # Idempotent addition: preserve current role when member already exists (never silently demote ADMIN)
            resolved_role = current_role if current_role is not None else HouseholdRole.MEMBER
        else:
            resolved_role = role if isinstance(role, HouseholdRole) else HouseholdRole(str(role))

        # Protect last-admin invariant when changing an existing member's role
        if current_role == HouseholdRole.ADMIN and resolved_role != HouseholdRole.ADMIN:
            other_admins = [
                uid for uid, r in self.member_roles.items() if uid != cleaned_user_id and r == HouseholdRole.ADMIN
            ]
            if not other_admins:
                raise InvariantViolationException(
                    "A household must keep at least one active administrator."
                )

        self.member_roles[cleaned_user_id] = resolved_role
        self.updated_at = datetime.now(timezone.utc)

    def remove_member(self, user_id: str) -> None:
        if user_id not in self.member_roles:
            raise InvariantViolationException(f"User {user_id} is not a member of household {self.id}.")
        if len(self.member_roles) <= 1:
            raise InvariantViolationException("Cannot remove the last member of a household.")
        if self.member_roles[user_id] == HouseholdRole.ADMIN:
            other_admins = [
                uid for uid, r in self.member_roles.items() if uid != user_id and r == HouseholdRole.ADMIN
            ]
            if not other_admins:
                raise InvariantViolationException(
                    "Cannot remove the last administrator of a household."
                )
        del self.member_roles[user_id]
        self.updated_at = datetime.now(timezone.utc)

    def is_member(self, user_id: str) -> bool:
        return user_id in self.member_roles

    def is_admin(self, user_id: str) -> bool:
        return self.member_roles.get(user_id) == HouseholdRole.ADMIN

    def get_member_role(self, user_id: str) -> Optional[HouseholdRole]:
        return self.member_roles.get(user_id)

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
    # Messaging Channel Management (Exclusive Aggregate Root Entry Point)
    # ---------------------------------------------------------
    def get_messaging_channel(self, provider: MessagingProvider) -> Optional[MessagingChannel]:
        for channel in self.messaging_channels:
            if channel.provider == provider:
                return channel
        return None

    def _get_or_create_messaging_channel(
        self, provider: MessagingProvider, now: datetime
    ) -> MessagingChannel:
        existing = self.get_messaging_channel(provider)
        if existing is not None:
            return existing
        channel = MessagingChannel(
            id=str(uuid.uuid4()),
            household_id=self.id,
            provider=provider,
            created_at=now,
            updated_at=now,
        )
        self.messaging_channels.append(channel)
        return channel

    def request_messaging_pairing(
        self,
        provider: MessagingProvider,
        pairing_code_hash: str,
        expires_at: datetime,
        now: Optional[datetime] = None,
    ) -> MessagingChannel:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException(
                "Cannot configure a messaging channel on an inactive household."
            )
        current = now or datetime.now(timezone.utc)
        channel = self._get_or_create_messaging_channel(provider, current)
        channel.start_pairing(pairing_code_hash=pairing_code_hash, expires_at=expires_at, now=current)
        self.updated_at = current
        return channel

    def complete_messaging_pairing(
        self,
        provider: MessagingProvider,
        external_chat_id: str,
        external_chat_title: Optional[str] = None,
        now: Optional[datetime] = None,
    ) -> MessagingChannel:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException(
                "Cannot link a messaging channel on an inactive household."
            )
        channel = self.get_messaging_channel(provider)
        if channel is None:
            raise InvariantViolationException("No pending pairing request exists for this provider.")
        current = now or datetime.now(timezone.utc)
        channel.complete_pairing(
            external_chat_id=external_chat_id,
            external_chat_title=external_chat_title,
            now=current,
        )
        self.updated_at = current
        return channel

    def pause_messaging_channel(
        self, provider: MessagingProvider, now: Optional[datetime] = None
    ) -> MessagingChannel:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException(
                "Cannot modify a messaging channel on an inactive household."
            )
        channel = self.get_messaging_channel(provider)
        if channel is None:
            raise InvariantViolationException("No hay ningún grupo conectado para pausar.")
        current = now or datetime.now(timezone.utc)
        channel.pause(now=current)
        self.updated_at = current
        return channel

    def resume_messaging_channel(
        self, provider: MessagingProvider, now: Optional[datetime] = None
    ) -> MessagingChannel:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException(
                "Cannot modify a messaging channel on an inactive household."
            )
        channel = self.get_messaging_channel(provider)
        if channel is None:
            raise InvariantViolationException("No hay ningún grupo pausado para reanudar.")
        current = now or datetime.now(timezone.utc)
        channel.resume(now=current)
        self.updated_at = current
        return channel

    def unlink_messaging_channel(
        self, provider: MessagingProvider, now: Optional[datetime] = None
    ) -> MessagingChannel:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException(
                "Cannot modify a messaging channel on an inactive household."
            )
        channel = self.get_messaging_channel(provider)
        if channel is None:
            raise InvariantViolationException("No hay ningún grupo conectado para desvincular.")
        current = now or datetime.now(timezone.utc)
        channel.unlink(now=current)
        self.updated_at = current
        return channel

    def migrate_messaging_chat(
        self,
        provider: MessagingProvider,
        new_external_chat_id: str,
        now: Optional[datetime] = None,
    ) -> MessagingChannel:
        if self.status != HouseholdStatus.ACTIVE:
            raise InvariantViolationException(
                "Cannot migrate a messaging channel on an inactive household."
            )
        channel = self.get_messaging_channel(provider)
        if channel is None:
            raise InvariantViolationException("No linked messaging channel exists to migrate.")
        current = now or datetime.now(timezone.utc)
        channel.migrate_chat(new_external_chat_id=new_external_chat_id, now=current)
        self.updated_at = current
        return channel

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
            # Matches explicit "cuenta 7880" / "cuenta no. 7880" without matching calendar years
            for m in re.finditer(r"\bcuenta\s+(?:no\.?\s*)?(\d{4})\b", zone, re.IGNORECASE):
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
