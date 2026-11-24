from typing import Any, Dict, List
import httpx
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.infrastructure.ai.exceptions import (
    EmbeddingDimensionMismatchException,
    EmbeddingException,
    LLMAuthenticationException,
    LLMRateLimitException,
    LLMTimeoutException,
)


class ExternalEmbeddingAdapter(EmbeddingProvider):
    """External API embeddings adapter supporting OpenAI / Gemini compatible endpoints."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        dimension: int = 1536,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        batch_size: int = 100,
    ) -> None:
        self.api_key = api_key
        self._model = model
        self._dimension = dimension
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.batch_size = batch_size

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def model_version(self) -> str:
        return "1"

    async def embed(self, texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        if not self.api_key:
            raise LLMAuthenticationException("Embedding API key is not configured in backend environment.")

        all_embeddings: List[List[float]] = []

        # Batch texts into chunks
        for i in range(0, len(texts), self.batch_size):
            chunk = texts[i : i + self.batch_size]
            chunk_embeddings = await self._embed_chunk(chunk)
            all_embeddings.extend(chunk_embeddings)

        return all_embeddings

    async def _embed_chunk(self, texts: List[str]) -> List[List[float]]:
        payload: Dict[str, Any] = {
            "model": self._model,
            "input": texts,
        }
        if "gemini" in self._model or "text-embedding-3" in self._model:
            payload["dimensions"] = self._dimension
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        try:
            async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                response = await client.post(
                    f"{self.base_url}/embeddings",
                    json=payload,
                    headers=headers,
                )

            if response.status_code == 401:
                raise LLMAuthenticationException("Invalid Embedding API Key.")
            if response.status_code == 429:
                raise LLMRateLimitException("Embedding API rate limit or quota exceeded.")
            if response.status_code != 200:
                raise EmbeddingException(f"Embedding API error {response.status_code}: {response.text}")

            data = response.json()
            items = data.get("data", [])
            # Sort items by index to guarantee input ordering
            sorted_items = sorted(items, key=lambda x: x.get("index", 0))

            chunk_vectors: List[List[float]] = []
            for item in sorted_items:
                vec = item["embedding"]
                if len(vec) != self._dimension:
                    raise EmbeddingDimensionMismatchException(
                        f"Expected dimension {self._dimension}, got {len(vec)}"
                    )
                chunk_vectors.append(vec)

            return chunk_vectors

        except httpx.TimeoutException as exc:
            raise LLMTimeoutException(f"Embedding API call timed out after {self.timeout_seconds}s") from exc
        except (httpx.NetworkError, httpx.RequestError) as exc:
            raise EmbeddingException(f"Network error calling Embedding API: {exc}") from exc
