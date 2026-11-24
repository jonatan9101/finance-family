from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class CitationDTO:
    chunk_id: str
    source_item_id: str
    title_or_sender: str
    date_or_time: str
    snippet: str
    formatted_citation: str


@dataclass(frozen=True)
class AnswerQuestionRequest:
    household_id: str
    user_id: str
    question: str
    top_k: int = 5


@dataclass(frozen=True)
class AnswerQuestionResponse:
    household_id: str
    question: str
    query_type: str  # "sql", "rag", "hybrid"
    answer: str
    has_sufficient_evidence: bool
    citations: List[CitationDTO] = field(default_factory=list)
    sql_data: Optional[Dict[str, Any]] = None
