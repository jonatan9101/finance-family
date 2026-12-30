import asyncio
import json
import random
from typing import Any, Awaitable, Callable, Dict, Optional
import httpx
from backend.app.application.ports.ai_exceptions import (
    LLMAuthenticationException,
    LLMClientErrorException,
    LLMException,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMValidationException,
)
from backend.app.application.ports.llm_provider import LLMProvider, LLMResponse


class ExternalLLMAdapter(LLMProvider):
    """External LLM adapter supporting OpenAI / Gemini compatible endpoints with bounded exponential backoff."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
        base_backoff_seconds: float = 1.0,
        max_tokens: int = 1024,
        client: Optional[httpx.AsyncClient] = None,
        sleep_fn: Optional[Callable[[float], Awaitable[None]]] = None,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max(0, int(max_retries))
        self.base_backoff_seconds = max(0.0, float(base_backoff_seconds))
        self.max_tokens = max(128, min(4096, int(max_tokens)))
        self._client = client
        self._sleep = sleep_fn or asyncio.sleep

    async def _post_completions(self, payload: Dict[str, Any], headers: Dict[str, str]) -> httpx.Response:
        if self._client is not None:
            return await self._client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
                timeout=self.timeout_seconds,
            )
        async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
            return await client.post(
                f"{self.base_url}/chat/completions",
                json=payload,
                headers=headers,
            )

    async def generate(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        response_schema: Optional[Dict[str, Any]] = None,
        temperature: float = 0.0,
    ) -> LLMResponse:
        if not self.api_key:
            raise LLMAuthenticationException("LLM API key is not configured in backend environment.")

        messages = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": prompt})

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": self.max_tokens,
        }

        if response_schema:
            if "generativelanguage.googleapis.com" in self.base_url:
                payload["response_format"] = {"type": "json_object"}
                messages[-1]["content"] = (
                    f"{prompt}\n\nResponde ÚNICAMENTE con un JSON válido que cumpla este esquema:\n"
                    f"{json.dumps(response_schema, ensure_ascii=False)}"
                )
            else:
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "structured_response",
                        "strict": True,
                        "schema": response_schema,
                    },
                }

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        for attempt in range(self.max_retries + 1):
            try:
                response = await self._post_completions(payload, headers)

                if response.status_code in (401, 403):
                    raise LLMAuthenticationException("Invalid LLM API Key.")
                if response.status_code in (429, 503):
                    if attempt < self.max_retries:
                        delay = self.base_backoff_seconds * (2**attempt) + random.uniform(0.0, 0.25)
                        await self._sleep(delay)
                        continue
                    raise LLMRateLimitException(
                        f"LLM rate limit or high demand ({response.status_code})."
                    )
                if 400 <= response.status_code < 500:
                    raise LLMClientErrorException(
                        f"LLM API client error ({response.status_code})."
                    )
                if response.status_code != 200:
                    if attempt < self.max_retries:
                        delay = self.base_backoff_seconds * (2**attempt) + random.uniform(0.0, 0.25)
                        await self._sleep(delay)
                        continue
                    raise LLMException(f"LLM API server error ({response.status_code}).")

                data = response.json()
                content = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})

                if response_schema:
                    try:
                        json.loads(content)
                    except (json.JSONDecodeError, TypeError) as exc:
                        raise LLMValidationException("LLM output is not valid JSON.") from exc

                return LLMResponse(
                    content=content,
                    model=data.get("model", self.model),
                    prompt_tokens=usage.get("prompt_tokens", 0),
                    completion_tokens=usage.get("completion_tokens", 0),
                    total_tokens=usage.get("total_tokens", 0),
                )

            except httpx.TimeoutException as exc:
                if attempt < self.max_retries:
                    await self._sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                raise LLMTimeoutException(f"LLM API timed out after {self.timeout_seconds}s.") from exc
            except (httpx.NetworkError, httpx.RequestError) as exc:
                if attempt < self.max_retries:
                    await self._sleep(self.base_backoff_seconds * (2**attempt))
                    continue
                raise LLMException(f"Network error calling LLM API ({exc.__class__.__name__}).") from exc

        raise LLMException("Max retries exceeded calling LLM API.")
