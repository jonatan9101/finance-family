from enum import Enum


class HouseholdStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class AccountType(str, Enum):
    SAVINGS = "savings"
    CHECKING = "checking"
    CASH = "cash"
    CREDIT_CARD = "credit_card"
    DIGITAL_WALLET = "digital_wallet"


class AccountStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"


class ImportStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"


class SourceType(str, Enum):
    WHATSAPP_TEXT = "whatsapp_text"
    IMAGE = "image"
    DOCUMENT = "document"


class MovementType(str, Enum):
    INCOME = "income"
    EXPENSE = "expense"


class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DISCARDED = "discarded"


class ExtractionMethod(str, Enum):
    RULES = "rules"
    LLM = "llm"
    HYBRID = "hybrid"
    MANUAL = "manual"


class ProcessingStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    PROCESSED = "processed"
    FAILED = "failed"


class QueryType(str, Enum):
    SQL = "sql"
    RAG = "rag"
    HYBRID = "hybrid"
