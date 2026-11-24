import math
import pytest
from backend.app.infrastructure.ai.embeddings.external_embeddings import ExternalEmbeddingAdapter
from backend.app.infrastructure.ai.embeddings.mock_embeddings import MockEmbeddingAdapter
from backend.app.infrastructure.ai.exceptions import LLMAuthenticationException
from backend.tests.async_helper import run_sync


def test_mock_embedding_dimension_and_metadata() -> None:
    adapter = MockEmbeddingAdapter(dimension=1536)
    assert adapter.dimension == 1536
    assert adapter.model_name == "mock-text-embedding-3-small"
    assert adapter.model_version == "v1"


def test_mock_embedding_batch_generation() -> None:
    adapter = MockEmbeddingAdapter(dimension=1536)
    texts = [
        "Pagué 45.000 de mercado",
        "Me consignaron 1.500.000 de salario",
        "Mañana pagaré servicios",
    ]
    vectors = run_sync(adapter.embed(texts))
    assert len(vectors) == 3

    for vec in vectors:
        assert len(vec) == 1536
        # Check L2 normalization: sum(x^2) should be approximately 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        assert abs(norm - 1.0) < 1e-4


def test_mock_embedding_deterministic_equality() -> None:
    adapter = MockEmbeddingAdapter(dimension=128)
    vec1 = run_sync(adapter.embed(["Texto idéntico"]))[0]
    vec2 = run_sync(adapter.embed(["Texto idéntico"]))[0]
    vec3 = run_sync(adapter.embed(["Texto diferente"]))[0]

    assert vec1 == vec2
    assert vec1 != vec3


def test_mock_embedding_empty_input() -> None:
    adapter = MockEmbeddingAdapter()
    assert run_sync(adapter.embed([])) == []


def test_external_embedding_requires_api_key() -> None:
    ext_adapter = ExternalEmbeddingAdapter(api_key="")
    with pytest.raises(LLMAuthenticationException, match="not configured"):
        run_sync(ext_adapter.embed(["Algún texto"]))
