from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# Household schemas
class CreateHouseholdRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    default_currency: str = Field(default="COP", min_length=3, max_length=3)


class AddMemberRequest(BaseModel):
    user_id: str = Field(..., min_length=1, max_length=128)
    role: Optional[str] = Field(default=None, pattern="^(admin|member)$")


class CreateAccountRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    account_type: str = Field(default="savings", max_length=32)
    currency: Optional[str] = Field(default=None, min_length=3, max_length=3)
    institution: Optional[str] = Field(default=None, max_length=100)
    last4: Optional[str] = Field(default=None, pattern="^[0-9]{4}$")


class AccountResponse(BaseModel):
    id: str
    household_id: str
    name: str
    account_type: str
    currency: str
    institution: Optional[str] = None
    last4: Optional[str] = None
    status: str
    created_at: str


class HouseholdMemberResponse(BaseModel):
    user_id: str
    is_owner: bool = False


class HouseholdResponse(BaseModel):
    id: str
    name: str
    status: str
    default_currency: str
    members: List[str]
    current_user_role: str = "member"
    accounts: List[AccountResponse] = []
    created_at: str


# Import schemas
class ImportBatchResponse(BaseModel):
    id: str
    household_id: str
    source_type: str
    original_filename: str
    status: str
    total_items: int
    processed_items: int
    error_summary: Optional[str] = None
    created_at: str


class ImportWhatsAppApiResponse(BaseModel):
    batch_id: str
    total_messages: int
    candidates_extracted: int
    status: str
    message: str


class ImportReceiptApiResponse(BaseModel):
    batch_id: str
    status: str
    extracted_text_preview: str
    candidate_created: bool
    candidate_id: Optional[str] = None
    message: str


# Financial movement review schemas
class ApproveMovementRequest(BaseModel):
    account_id: Optional[str] = Field(default=None, max_length=64)


class CorrectMovementRequest(BaseModel):
    amount: Decimal = Field(..., gt=0, le=Decimal("999999999999.99"))
    category: str = Field(..., min_length=1, max_length=80)
    description: str = Field(..., min_length=1, max_length=300)
    transaction_date: date
    currency: str = Field(default="COP", min_length=3, max_length=3)
    account_id: Optional[str] = Field(default=None, max_length=64)


class DiscardMovementRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


class FinancialEntryResponse(BaseModel):
    id: str
    household_id: str
    account_id: Optional[str] = None
    account_name: Optional[str] = None
    movement_type: str
    amount: str
    currency: str
    transaction_date: str
    category: str
    description: str
    review_status: str
    source_type: str
    sender: Optional[str] = None
    has_evidence_file: bool = False
    file_name: Optional[str] = None
    evidence_snippet: Optional[str] = None
    approved_by: Optional[str] = None
    reviewed_at: Optional[str] = None
    discard_reason: Optional[str] = None


class EvidenceUrlResponse(BaseModel):
    url: str
    expires_in_seconds: int
    mime_type: str
    file_name: str


class TelegramChannelStatusResponse(BaseModel):
    provider: str
    status: str
    status_label: str
    chat_title: Optional[str] = None
    linked_at: Optional[str] = None
    pairing_expires_at: Optional[str] = None
    bot_username: Optional[str] = None
    can_manage: bool


class TelegramPairingCodeResponse(BaseModel):
    code: str
    command: str
    expires_at: str
    expires_in_seconds: int
    bot_username: Optional[str] = None
    status: str


class FinancialSummaryResponse(BaseModel):
    household_id: str
    total_income: str
    total_expense: str
    net_balance: str
    approved_count: int
    pending_count: int
    discarded_count: int


# AI QA Schemas
class AskQuestionApiRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=1000)
    top_k: int = Field(default=5, ge=1, le=20)


class CitationApiResponse(BaseModel):
    chunk_id: str
    source_item_id: str
    title_or_sender: str
    date_or_time: str
    snippet: str
    formatted_citation: str


class AskQuestionApiResponse(BaseModel):
    household_id: str
    question: str
    query_type: str
    answer: str
    has_sufficient_evidence: bool
    citations: List[CitationApiResponse]
    sql_data: Optional[Dict[str, Any]] = None
