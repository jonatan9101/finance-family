import hashlib
import math
from typing import List
from backend.app.application.ports.embedding_provider import EmbeddingProvider


class MockEmbeddingAdapter(EmbeddingProvider):
    """Deterministic Mock Embedding Adapter.
    
    Produces normalized L2 vectors of fixed dimension (default 1536).
    Identical texts yield identical vectors.
    Texts with similar keywords yield higher cosine similarity.
    """

    def __init__(
        self,
        dimension: int = 1536,
        model_name: str = "mock-text-embedding-3-small",
        model_version: str = "v1",
    ) -> None:
        self._dimension = dimension
        self._model_name = model_name
        self._model_version = model_version

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def model_version(self) -> str:
        return self._model_version

    async def embed(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []

        embeddings = []
        for text in texts:
            vec = self._text_to_vector(text)
            embeddings.append(vec)
        return embeddings

    def _text_to_vector(self, text: str) -> List[float]:
        # Generate pseudo-random deterministic floats using hashlib
        vec: List[float] = []
        words = text.lower().split()
        seed_bytes = text.encode("utf-8")

        # Create repeating hash stream
        for i in range(self._dimension):
            h = hashlib.sha256(seed_bytes + i.to_bytes(4, byteorder="big")).digest()
            val = int.from_bytes(h[:4], byteorder="big", signed=True) / (2**31)
            # Add semantic keyword bias for similar words
            if any(w in words for w in ["mercado", "almuerzo", "comida", "compré", "pagué"]):
                val += 0.5 if i % 10 == 0 else 0.0
            if any(w in words for w in ["salario", "consignaron", "ingreso"]):
                val += 0.5 if i % 10 == 1 else 0.0
            vec.append(val)

        # L2 Normalize the vector so sum of squares = 1.0
        norm = math.sqrt(sum(x * x for x in vec))
        if norm > 0:
            vec = [round(x / norm, 6) for x in vec]
        return vec
