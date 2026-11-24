import asyncio
import json
import re
import time
from typing import Any, Callable, Dict, Optional
from backend.app.application.ports.llm_provider import LLMProvider, LLMResponse
from backend.app.infrastructure.ai.exceptions import LLMRateLimitException, LLMTimeoutException


class MockLLMAdapter(LLMProvider):
    """Deterministic mock LLM adapter for testing and local execution without API keys.
    
    Can simulate:
    - Structured financial extraction (evaluating payment cues, amounts, dates)
    - Query routing (SQL, RAG, Hybrid)
    - Question answering with verifiable citations
    - Configurable timeouts and rate limit errors for resilience testing
    """

    def __init__(
        self,
        model_name: str = "mock-gpt-4o",
        simulated_delay_s: float = 0.0,
        fail_with_timeout: bool = False,
        fail_with_rate_limit: bool = False,
        custom_responder: Optional[Callable[[str], str]] = None,
    ) -> None:
        self.model_name = model_name
        self.simulated_delay_s = simulated_delay_s
        self.fail_with_timeout = fail_with_timeout
        self.fail_with_rate_limit = fail_with_rate_limit
        self.custom_responder = custom_responder
        self.call_count = 0

    async def generate(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        response_schema: Optional[Dict[str, Any]] = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        self.call_count += 1

        if self.simulated_delay_s > 0:
            await asyncio.sleep(self.simulated_delay_s)

        if self.fail_with_timeout:
            raise LLMTimeoutException("Simulated LLM call timeout")

        if self.fail_with_rate_limit:
            raise LLMRateLimitException("Simulated LLM rate limit exceeded (429)")

        start_time = time.perf_counter()

        if self.custom_responder:
            content = self.custom_responder(prompt)
        elif response_schema:
            content = self._generate_structured_response(prompt, response_schema)
        else:
            content = self._generate_text_response(prompt, system_instruction)

        latency_ms = (time.perf_counter() - start_time) * 1000

        return LLMResponse(
            content=content,
            model=self.model_name,
            prompt_tokens=len(prompt.split()),
            completion_tokens=len(content.split()),
            total_tokens=len(prompt.split()) + len(content.split()),
            latency_ms=latency_ms,
        )

    def _generate_structured_response(self, prompt: str, schema: Dict[str, Any]) -> str:
        prompt_lower = prompt.lower()

        # If schema is for query routing
        if "query_type" in str(schema):
            has_sql_signal = any(k in prompt_lower for k in ["cuánto gastamos", "cuanto gastamos", "total", "saldo", "balance", "gastos más altos", "reporte"])
            has_rag_signal = any(k in prompt_lower for k in ["quién", "quien", "mencionó", "menciono", "conversación", "conversacion", "acordó", "acordo", "acordado", "qué dijo", "que dijo", "qué se dijo"])
            if has_sql_signal and has_rag_signal:
                query_type = "hybrid"
            elif has_sql_signal:
                query_type = "sql"
            else:
                query_type = "rag"
            return json.dumps({
                "query_type": query_type,
                "confidence": 0.95,
                "reasoning": f"Query classified as {query_type} based on keywords",
            })

        # If schema is for financial candidate extraction
        is_question = "?" in prompt or "¿" in prompt
        is_future = any(w in prompt_lower for w in ["mañana", "próximo", "pagaré", "voy a pagar", "planeo"])
        is_hypothetical = any(w in prompt_lower for w in ["si compramos", "cotización", "tal vez", "podríamos"])

        # Extract amounts: e.g. 45.000, 1.500.000, 45000, $ 100.000
        amount_match = re.search(r"\$?\s*([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]{2})?|[0-9]+)", prompt)
        amount_val = 0.0
        if amount_match:
            raw_num = amount_match.group(1).replace(".", "").replace(",", ".")
            try:
                amount_val = float(raw_num)
            except ValueError:
                amount_val = 0.0

        is_income = any(w in prompt_lower for w in ["salario", "consignaron", "ingreso", "cobré", "nómina", "me pagaron"])
        movement_type = "income" if is_income else "expense"

        # Event status
        if is_question:
            event_status = "question"
        elif is_future:
            event_status = "future_intention"
        elif is_hypothetical:
            event_status = "hypothetical"
        elif amount_val > 0 and any(w in prompt_lower for w in ["pagué", "consignaron", "compré", "gasté", "transferí", "total pagado"]):
            event_status = "completed"
        else:
            event_status = "insufficient_evidence"

        # Category detection
        category = "Sin Categoría"
        if any(w in prompt_lower for w in ["mercado", "almuerzo", "cena", "comida", "éxito", "supermercado"]):
            category = "Alimentación"
        elif any(w in prompt_lower for w in ["luz", "agua", "gas", "energía", "internet", "servicios"]):
            category = "Servicios Públicos"
        elif any(w in prompt_lower for w in ["colegio", "matrícula", "cuaderno", "útiles", "universidad"]):
            category = "Educación"
        elif any(w in prompt_lower for w in ["salario", "nómina", "sueldo"]):
            category = "Salario e Ingresos"
        elif any(w in prompt_lower for w in ["farmacia", "medicamento", "médico", "salud"]):
            category = "Salud"

        return json.dumps({
            "has_movement": event_status == "completed" and amount_val > 0,
            "movement_type": movement_type,
            "amount": amount_val,
            "currency": "COP",
            "transaction_date": "2026-11-15",
            "description": prompt.strip().split("\n")[0][:100],
            "category_suggestion": category,
            "evidence_text": prompt.strip()[:200],
            "event_status": event_status,
            "confidence": 0.90 if event_status == "completed" else 0.50,
            "needs_review": True,
        })

    def _generate_text_response(self, prompt: str, system_instruction: Optional[str]) -> str:
        prompt_lower = prompt.lower()
        
        # Check if context evidence is present
        if "<context_evidence>" in prompt:
            evidence_part = prompt.split("<context_evidence>")[1].split("</context_evidence>")[0].lower()
            # If query is about something clearly absent from evidence
            absent_keywords = ["gimnasio", "parís", "paris", "crucero", "europa", "vacaciones", "desconocido", "inexistente"]
            if any(w in prompt_lower for w in absent_keywords) and not any(w in evidence_part for w in absent_keywords):
                return "No se encontró evidencia suficiente en las conversaciones o comprobantes del hogar para responder la pregunta."

        if "colegio" in prompt_lower:
            return "Según los registros y conversaciones, se pagaron $ 100.000 de matrícula y María mencionó comprar libros la próxima semana. [Fuente: item-colegio]"
        return "Respuesta generada basada en la evidencia proporcionada. [Fuente: item-ref-1]"
