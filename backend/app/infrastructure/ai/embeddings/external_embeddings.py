import asyncio
import random
from typing import Any, Awaitable, Callable, Dict, List, Optional
import httpx
from backend.app.application.ports.embedding_provider import EmbeddingProvider
from backend.app.infrastructure.ai.exceptions import (
    EmbeddingClientErrorException,
    EmbeddingDimensionMismatchException,
    EmbeddingException,
    LLMAuthenticationException,
    LLMRateLimitException,
    LLMTimeoutException,
)


class ExternalEmbeddingAdapter(EmbeddingProvider):
    """External API embeddings adapter supporting OpenAI / Gemini compatible endpoints with bounded retries."""

    def __init__(
        self,
        api_key: str,
        model: str = "text-embedding-3-small",
        dimension: int = 1536,
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        batch_size: int = 100,
        max_retries: int = 3,
        base_backoff_seconds: float = 1.0,
        client: Optional[httpx.AsyncClient] = None,
        sleep_fn: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        self.api_key = api_key
        self._model = model
        self._dimension = dimension
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.batch_size = batch_size
        self.max_retries = max(1, int(max_retries))
        self.base_backoff_seconds = max(0.0, float(base_backoff_seconds))
        self._client = client
        self._sleep = sleep_fn or asyncio.sleep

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

        for i in range(0, len(texts), self.batch_size):
            chunk = texts[i : i + self.batch_size]
            chunk_embeddings = await self._embed_chunk(chunk)
            all_embeddings.extend(chunk_embeddings)

        return all_embeddings

    async def _post_embeddings(self, payload: Dict[str, Any], headers: Dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(
                f"{self.base_url}/embeddings",
                json=payload,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            return await client.post(
                f"{self.base_url}/embeddings",
                json=payload,
                headers=headers,
            )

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

        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries):
            try:
                response = await self._post_embeddings(payload, headers)

                if response.status_code in (401, 403):
                    raise LLMAuthenticationException("Invalid Embedding API Key.")

                if response.status_code in (429, 503):
                    exc: Exception = (
                        LLMRateLimitException("Embedding API rate limit or quota exceeded.")
                        if response.status_code == 429
                        else EmbeddingException(f"Embedding API temporarily unavailable ({response.status_code}).")
                    )
                    last_error = exc
                    if attempt < self.max_retries - 1:
                        delay = self.base_backoff_seconds * (2**attempt) + random.uniform(0.0, 0.25)
                        await self._sleep(delay)
                        continue
                    raise exc

                if 400 <= response.status_code < 500:
                    raise EmbeddingClientErrorException(
                        f"Embedding API client error ({response.status_code})."
                    )

                if response.status_code != 200:
                    raise EmbeddingException(
                        f"Embedding API error {response.status_code}."
                    )

                data = response.json()
                items = data.get("data", [])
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

            except (
                LLMAuthenticationException,
                EmbeddingDimensionMismatchException,
                EmbeddingClientErrorException,
            ):
                raise
            except (LLMRateLimitException, EmbeddingException):
                raise
            except httpx.TimeoutException as exc:
                last_error = LLMTimeoutException(
                    f"Embedding API call timed out after {self.timeout_seconds}s"
                )
                if attempt < self.max_retries - 1:
                    delay = self.base_backoff_seconds * (2**attempt)
                    await self._sleep(delay)
                    continue
                raise last_error from exc
            except (httpx.NetworkError, httpx.RequestError) as exc:
                last_error = EmbeddingException(f"Network error calling Embedding API: {exc.__class__.__name__}")
                if attempt < self.max_retries - 1:
                    delay = self.base_backoff_seconds * (2**attempt)
                    await self._sleep(delay)
                    continue
                raise last_error from exc

        if last_error:
            raise last_error
        raise EmbeddingException("Embedding API request failed unexpectedly.")
