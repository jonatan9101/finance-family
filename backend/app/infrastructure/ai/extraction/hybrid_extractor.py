import json
import re
from typing import Optional, Protocol
from backend.app.application.ports.llm_provider import LLMProvider
from backend.app.domain.financial_entry.financial_entry import FinancialEntry
from backend.app.domain.shared.category import Category
from backend.app.domain.shared.enums import ExtractionMethod, MovementType
from backend.app.domain.shared.money import Money
from backend.app.domain.shared.source_reference import SourceReference
from backend.app.domain.shared.transaction_date import TransactionDate
from backend.app.domain.source_item.source_item import SourceItem
from backend.app.infrastructure.ai.extraction.rule_based_extractor import RuleBasedExtractor
from backend.app.infrastructure.ai.extraction.schemas import RawExtractionSchema


class FinancialExtractor(Protocol):
    """Port for extracting candidate financial entries from source items."""

    async def extract_candidate(self, source_item: SourceItem) -> Optional[FinancialEntry]:
        ...


class HybridFinancialExtractor(FinancialExtractor):
    """Hybrid extractor: Deterministic rules fast-path + LLM API with Pydantic validation."""

    MEDIA_PLACEHOLDERS = (
        "<image omitted>",
        "<media omitted>",
        "<video omitted>",
        "<audio omitted>",
        "<sticker omitted>",
        "<document omitted>",
        "<multimedia omitido>",
        "imagen omitida",
        "audio omitido",
        "video omitido",
        "sticker omitido",
        "null",
    )

    def __init__(self, llm_provider: LLMProvider) -> None:
        self.llm = llm_provider
        self.rules = RuleBasedExtractor()

    async def extract_candidate(self, source_item: SourceItem) -> Optional[FinancialEntry]:
        text = (source_item.extracted_text or source_item.original_text or "").strip()
        if not text or source_item.is_system_message:
            return None

        # Guardrail 1: Never send omitted-media placeholders or digitless messages to the LLM
        # (prevents LLM hallucinations on "<image omitted>" or casual greetings like "Hola")
        text_lower = text.lower().strip()
        if any(ph == text_lower or ph in text_lower for ph in self.MEDIA_PLACEHOLDERS) and not re.search(r"\d", text):
            return None
        if not re.search(r"\d", text):
            return None

        default_date_str = (
            source_item.occurred_at.strftime("%Y-%m-%d")
            if source_item.occurred_at
            else None
        )

        # Step 1: Run Deterministic Rules
        rule_res = self.rules.extract(text, default_date=default_date_str)

        # High confidence rules decision
        if rule_res.event_status in ("question", "future_intention", "hypothetical"):
            return None

        if rule_res.has_movement and rule_res.confidence >= 0.90:
            return self._build_domain_candidate(
                household_id=source_item.household_id,
                source_item=source_item,
                schema_out=rule_res,
                method=ExtractionMethod.RULES,
            )

        # Step 2: Complex / Ambiguous text -> Delegate to LLM with strict anti-hallucination prompt
        schema_dict = RawExtractionSchema.model_json_schema()
        llm_resp = await self.llm.generate(
            prompt=(
                "Analiza el siguiente texto y extrae un movimiento financiero SOLO si describe explícitamente "
                "un pago, compra o ingreso YA REALIZADO con un monto numérico presente en el texto. "
                "Si el texto NO contiene un monto numérico real o es una pregunta/intención futura/placeholder, "
                "DEBES responder has_movement=false y event_status='insufficient_evidence'. "
                "NUNCA inventes montos, fechas, nombres ni comercios.\n\n"
                f"Texto:\n{text}"
            ),
            response_schema=schema_dict,
        )

        try:
            parsed = json.loads(llm_resp.content)
            llm_output = RawExtractionSchema(**parsed)
        except Exception:
            return None

        if not llm_output.has_movement or llm_output.event_status != "completed":
            return None

        return self._build_domain_candidate(
            household_id=source_item.household_id,
            source_item=source_item,
            schema_out=llm_output,
            method=ExtractionMethod.HYBRID if rule_res.amount else ExtractionMethod.LLM,
        )

    def _build_domain_candidate(
        self,
        household_id: str,
        source_item: SourceItem,
        schema_out: RawExtractionSchema,
        method: ExtractionMethod,
    ) -> Optional[FinancialEntry]:
        if not schema_out.amount or schema_out.amount <= 0:
            return None

        money = Money(schema_out.amount, schema_out.currency or "COP")
        movement_type = (
            MovementType.INCOME if schema_out.movement_type == "income" else MovementType.EXPENSE
        )
        t_date = TransactionDate(schema_out.transaction_date or "2026-11-15")
        category = Category(schema_out.category_suggestion or "Sin Categoría")
        source_ref = SourceReference(
            source_item_id=source_item.id,
            original_text=source_item.original_text,
            line_number=source_item.line_number,
            storage_path=source_item.storage_path,
        )

        # Invariant: Always starts in PENDING status
        return FinancialEntry.create_candidate(
            household_id=household_id,
            movement_type=movement_type,
            amount=money,
            transaction_date=t_date,
            description=schema_out.description or source_item.original_text[:100],
            category=category,
            source_item_id=source_item.id,
            source_reference=source_ref,
            extraction_method=method,
            confidence=schema_out.confidence,
            notes=f"Evidencia: {schema_out.evidence_text}",
        )
