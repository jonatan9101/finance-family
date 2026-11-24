import json
import pytest
from backend.app.infrastructure.ai.exceptions import (
    LLMAuthenticationException,
    LLMRateLimitException,
    LLMTimeoutException,
)
from backend.app.infrastructure.ai.llm.external_llm import ExternalLLMAdapter
from backend.app.infrastructure.ai.llm.mock_llm import MockLLMAdapter
from backend.tests.async_helper import run_sync


def test_mock_llm_text_generation() -> None:
    mock_llm = MockLLMAdapter()
    response = run_sync(mock_llm.generate("Hola, ¿cuánto pagamos del colegio?"))
    assert "colegio" in response.content.lower()
    assert response.model == "mock-gpt-4o"
    assert response.total_tokens > 0


def test_mock_llm_structured_financial_extraction() -> None:
    mock_llm = MockLLMAdapter()
    schema = {"type": "object", "properties": {"has_movement": {"type": "boolean"}}}

    # Case 1: Completed payment
    resp1 = run_sync(mock_llm.generate("Pagué 45.000 de mercado en el Éxito", response_schema=schema))
    data1 = json.loads(resp1.content)
    assert data1["has_movement"] is True
    assert data1["amount"] == 45000.0
    assert data1["movement_type"] == "expense"
    assert data1["category_suggestion"] == "Alimentación"
    assert data1["event_status"] == "completed"

    # Case 2: Future intention
    resp2 = run_sync(mock_llm.generate("Mañana pagaré 100.000 del colegio", response_schema=schema))
    data2 = json.loads(resp2.content)
    assert data2["has_movement"] is False
    assert data2["event_status"] == "future_intention"

    # Case 3: Question
    resp3 = run_sync(mock_llm.generate("¿Cuánto nos costó el almuerzo?", response_schema=schema))
    data3 = json.loads(resp3.content)
    assert data3["has_movement"] is False
    assert data3["event_status"] == "question"


def test_mock_llm_query_routing() -> None:
    mock_llm = MockLLMAdapter()
    schema = {"type": "object", "properties": {"query_type": {"type": "string"}}}

    # SQL query
    resp_sql = run_sync(mock_llm.generate("¿Cuánto gastamos en total este mes?", response_schema=schema))
    assert json.loads(resp_sql.content)["query_type"] == "sql"

    # RAG query
    resp_rag = run_sync(mock_llm.generate("¿Qué se dijo del seguro del carro?", response_schema=schema))
    assert json.loads(resp_rag.content)["query_type"] == "rag"

    # Hybrid query
    resp_hyb = run_sync(mock_llm.generate("¿Cuánto gastamos en el colegio y qué acordó María?", response_schema=schema))
    assert json.loads(resp_hyb.content)["query_type"] == "hybrid"


def test_mock_llm_simulated_errors() -> None:
    timeout_llm = MockLLMAdapter(fail_with_timeout=True)
    with pytest.raises(LLMTimeoutException):
        run_sync(timeout_llm.generate("Test prompt"))

    rate_limit_llm = MockLLMAdapter(fail_with_rate_limit=True)
    with pytest.raises(LLMRateLimitException):
        run_sync(rate_limit_llm.generate("Test prompt"))


def test_external_llm_requires_api_key() -> None:
    external_llm = ExternalLLMAdapter(api_key="")
    with pytest.raises(LLMAuthenticationException, match="not configured"):
        run_sync(external_llm.generate("Test prompt"))
