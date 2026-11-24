import asyncio
import json
from typing import Any, Dict, Optional
import httpx
from backend.app.application.ports.llm_provider import LLMProvider, LLMResponse
from backend.app.infrastructure.ai.exceptions import (
    LLMAuthenticationException,
    LLMException,
    LLMRateLimitException,
    LLMTimeoutException,
    LLMValidationException,
)


class ExternalLLMAdapter(LLMProvider):
    """External LLM adapter supporting OpenAI / Gemini / compatible OpenAI-compatible API endpoints."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o-mini",
        base_url: str = "https://api.openai.com/v1",
        timeout_seconds: float = 30.0,
        max_retries: int = 2,
    ) -> None:
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries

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
                async with httpx.AsyncClient(timeout=self.timeout_seconds) as client:
                    response = await client.post(
                        f"{self.base_url}/chat/completions",
                        json=payload,
                        headers=headers,
                    )

                if response.status_code == 401:
                    raise LLMAuthenticationException("Invalid LLM API Key.")
                if response.status_code in (429, 503):
                    if attempt < self.max_retries:
                        await asyncio.sleep(1.5 * (attempt + 1))
                        continue
                    raise LLMRateLimitException(
                        f"LLM rate limit or high demand ({response.status_code}): {response.text[:300]}"
                    )
                if response.status_code != 200:
                    raise LLMException(f"LLM API returned error {response.status_code}: {response.text}")

                data = response.json()
                content = data["choices"][0]["message"]["content"]
                usage = data.get("usage", {})

                if response_schema:
                    try:
                        json.loads(content)
                    except json.JSONDecodeError as exc:
                        raise LLMValidationException(f"LLM output is not valid JSON: {content}") from exc

                return LLMResponse(
                    content=content,
                    model=data.get("model", self.model),
                    prompt_tokens=usage.get("prompt_tokens", 0),
                    completion_tokens=usage.get("completion_tokens", 0),
                    total_tokens=usage.get("total_tokens", 0),
                )

            except httpx.TimeoutException as exc:
                if attempt == self.max_retries:
                    raise LLMTimeoutException(f"LLM API timed out after {self.timeout_seconds}s") from exc
            except (httpx.NetworkError, httpx.RequestError) as exc:
                if attempt == self.max_retries:
                    raise LLMException(f"Network error calling LLM API: {exc}") from exc

        raise LLMException("Max retries exceeded calling LLM API.")
