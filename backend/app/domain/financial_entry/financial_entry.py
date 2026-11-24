from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
import uuid
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import ExtractionMethod, MovementType, ReviewStatus
from backend.app.domain.shared.exceptions import InvariantViolationException
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.source_reference import SourceReference
from backend.app.domain.shared.transaction_date import TransactionDate


@dataclass
class FinancialEntry:
    """FinancialEntry Aggregate Root.
    
    Represents an income or expense candidate or confirmed movement.
    Enforces that money must be strictly positive, candidates start as Pending,
    and only authorized users can approve or discard entries.
    """

    id: str
    household_id: str
    movement_type: MovementType
    amount: Money
    transaction_date: TransactionDate
    description: str
    category: Category
    review_status: ReviewStatus = ReviewStatus.PENDING
    account_id: Optional[str] = None
    source_item_id: Optional[str] = None
    source_reference: Optional[SourceReference] = None
    extraction_method: ExtractionMethod = ExtractionMethod.RULES
    confidence: float = 1.0
    notes: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    discarded_by: Optional[str] = None
    discarded_at: Optional[datetime] = None
    discard_reason: Optional[str] = None
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: Optional[datetime] = None

    def __post_init__(self) -> None:
        if not self.id:
            object.__setattr__(self, "id", str(uuid.uuid4()))
        if not self.household_id or not isinstance(self.household_id, str):
            raise InvariantViolationException("household_id must be a non-empty string.")
        if not isinstance(self.amount, Money):
            raise InvariantViolationException(f"amount must be a Money instance. Received {type(self.amount).__name__}")
        # Invariant: amount must be strictly greater than zero
        if not self.amount.is_positive():
            raise InvariantViolationException(
                f"Financial movement amount must be strictly positive (> 0). Received: {self.amount.amount}"
            )
        if not isinstance(self.movement_type, MovementType):
            raise InvariantViolationException(f"Invalid movement_type: {self.movement_type}")
        if not isinstance(self.transaction_date, TransactionDate):
            raise InvariantViolationException(f"Invalid transaction_date: {self.transaction_date}")
        if not isinstance(self.category, Category):
            raise InvariantViolationException(f"Invalid category: {self.category}")
        if not self.description or not isinstance(self.description, str) or not self.description.strip():
            raise InvariantViolationException("Description must be a non-empty string.")
        object.__setattr__(self, "description", self.description.strip())

    @classmethod
    def create_candidate(
        cls,
        household_id: str,
        movement_type: MovementType,
        amount: Money,
        transaction_date: TransactionDate,
        description: str,
        category: Optional[Category] = None,
        account_id: Optional[str] = None,
        source_item_id: Optional[str] = None,
        source_reference: Optional[SourceReference] = None,
        extraction_method: ExtractionMethod = ExtractionMethod.RULES,
        confidence: float = 1.0,
        notes: Optional[str] = None,
    ) -> "FinancialEntry":
        """Creates a new financial entry in PENDING review status."""
        return cls(
            id=str(uuid.uuid4()),
            household_id=household_id,
            movement_type=movement_type,
            amount=amount,
            transaction_date=transaction_date,
            description=description,
            category=category or Category.uncategorized(),
            review_status=ReviewStatus.PENDING,
            account_id=account_id,
            source_item_id=source_item_id,
            source_reference=source_reference,
            extraction_method=extraction_method,
            confidence=max(0.0, min(1.0, confidence)),
            notes=notes,
            created_at=datetime.now(timezone.utc),
        )

    def is_pending(self) -> bool:
        return self.review_status == ReviewStatus.PENDING

    def is_approved(self) -> bool:
        return self.review_status == ReviewStatus.APPROVED

    def is_discarded(self) -> bool:
        return self.review_status == ReviewStatus.DISCARDED

    def correct(
        self,
        amount: Optional[Money] = None,
        movement_type: Optional[MovementType] = None,
        transaction_date: Optional[TransactionDate] = None,
        description: Optional[str] = None,
        category: Optional[Category] = None,
        account_id: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> None:
        """Corrects details while entry is in PENDING status."""
        if not self.is_pending():
            raise InvariantViolationException(
                f"Cannot correct entry in state '{self.review_status.value}'. Only 'pending' entries can be modified."
            )
        if amount is not None:
            if not amount.is_positive():
                raise InvariantViolationException("Corrected amount must be strictly greater than zero.")
            self.amount = amount
        if movement_type is not None:
            self.movement_type = movement_type
        if transaction_date is not None:
            self.transaction_date = transaction_date
        if description is not None:
            if not description.strip():
                raise InvariantViolationException("Corrected description cannot be empty.")
            self.description = description.strip()
        if category is not None:
            self.category = category
        if account_id is not None:
            if not isinstance(account_id, str) or not account_id.strip():
                raise InvariantViolationException("Corrected account_id must be a non-empty string.")
            self.account_id = account_id.strip()
        if notes is not None:
            self.notes = notes
        self.updated_at = datetime.now(timezone.utc)

    def approve(self, user_id: str, account_id: Optional[str] = None) -> None:
        """Approves a pending financial entry, requiring settlement to an active household account."""
        if not user_id or not isinstance(user_id, str):
            raise InvariantViolationException("Approving user_id must be provided.")
        if not self.is_pending():
            raise InvariantViolationException(
                f"Cannot approve entry in state '{self.review_status.value}'. Only 'pending' entries can be approved."
            )
        target_account_id = account_id or self.account_id
        if not target_account_id or not isinstance(target_account_id, str) or not target_account_id.strip():
            raise InvariantViolationException(
                "Todo ingreso o gasto aprobado debe estar asentado en una cuenta del hogar (account_id requerido)."
            )
        self.account_id = target_account_id.strip()
        self.review_status = ReviewStatus.APPROVED
        self.approved_by = user_id
        self.approved_at = datetime.now(timezone.utc)
        self.updated_at = self.approved_at

    def discard(self, user_id: str, reason: Optional[str] = None) -> None:
        """Discards a pending financial entry with traceability."""
        if not user_id or not isinstance(user_id, str):
            raise InvariantViolationException("Discarding user_id must be provided.")
        if not self.is_pending():
            raise InvariantViolationException(
                f"Cannot discard entry in state '{self.review_status.value}'. Only 'pending' entries can be discarded."
            )
        self.review_status = ReviewStatus.DISCARDED
        self.discarded_by = user_id
        self.discarded_at = datetime.now(timezone.utc)
        self.discard_reason = reason
        self.updated_at = self.discarded_at
