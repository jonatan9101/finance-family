import json
import re
from enum import Enum
from typing import Optional
from backend.app.application.ports.llm_provider import LLMProvider


class QueryType(str, Enum):
    SQL = "sql"
    RAG = "rag"
    HYBRID = "hybrid"


class QueryRouter:
    """Routes queries to SQL, RAG, or HYBRID based on intent.
    
    Invariant: No arbitrary SQL is generated. Intent is classified deterministically
    or via LLM structured output, mapping exclusively to safe, pre-parameterized
    repository queries.
    """

    def __init__(self, llm_provider: Optional[LLMProvider] = None) -> None:
        self.llm_provider = llm_provider

    async def route(self, question: str) -> QueryType:
        q_lower = question.lower()

        # Deterministic keyword checks for speed and reliability
        has_sql_signal = any(
            k in q_lower
            for k in [
                "cuánto gastamos",
                "cuanto gastamos",
                "cuánto se gastó",
                "cuanto se gasto",
                "cuánto gasté",
                "cuanto gaste",
                "cuánto dinero",
                "cuanto dinero",
                "por categoría",
                "por categoria",
                "total",
                "saldo",
                "balance",
                "gastos más altos",
                "reporte",
                "ingresos totales",
                "gastos totales",
                "suma de",
            ]
        )
        has_rag_signal = any(
            k in q_lower
            for k in [
                "quién",
                "quien",
                "mencionó",
                "menciono",
                "conversación",
                "conversacion",
                "acordó",
                "acordo",
                "acordado",
                "qué dijo",
                "que dijo",
                "qué se dijo",
                "por qué",
                "por que",
                "comprobante",
                "foto",
                "recibo",
                "charla",
            ]
        )

        if has_sql_signal and has_rag_signal:
            return QueryType.HYBRID
        if has_sql_signal and not has_rag_signal:
            return QueryType.SQL
        if has_rag_signal and not has_sql_signal:
            return QueryType.RAG

        # If LLM provider is available, use structured classification
        if self.llm_provider:
            schema = {
                "type": "object",
                "properties": {
                    "query_type": {"type": "string", "enum": ["sql", "rag", "hybrid"]},
                    "reasoning": {"type": "string"},
                },
                "required": ["query_type"],
            }
            try:
                res = await self.llm_provider.generate(
                    prompt=f"Clasifica el tipo de consulta financiera familiar: '{question}'",
                    response_schema=schema,
                    temperature=0.0,
                )
                data = json.loads(res.content)
                val = data.get("query_type", "rag").lower()
                if val == "sql":
                    return QueryType.SQL
                elif val == "hybrid":
                    return QueryType.HYBRID
                else:
                    return QueryType.RAG
            except Exception:
                pass

        return QueryType.RAG
