import json
import time
from abc import ABC, abstractmethod
from typing import Any

import httpx


class AIProviderError(RuntimeError):
    pass


class AIProvider(ABC):
    name: str

    @abstractmethod
    def generate_json(self, prompt: str, max_attempts: int = 3) -> dict[str, Any]:
        """Generate a JSON object, retrying transient failures."""


class GroqProvider(AIProvider):
    name = "groq"

    def __init__(self, api_key: str, model: str = "llama-3.3-70b-versatile"):
        self.api_key = api_key
        self.model = model

    def generate_json(self, prompt: str, max_attempts: int = 3) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(max_attempts):
            try:
                response = httpx.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json={
                        "model": self.model,
                        "messages": [{"role": "user", "content": prompt}],
                        "response_format": {"type": "json_object"},
                        "temperature": 0,
                    },
                    timeout=30,
                )
                if response.status_code >= 500 or response.status_code == 429:
                    raise httpx.HTTPStatusError("retryable provider error", request=response.request, response=response)
                response.raise_for_status()
                content = response.json()["choices"][0]["message"]["content"]
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ValueError("Provider returned a non-object JSON response")
                return data
            except (httpx.HTTPError, KeyError, json.JSONDecodeError, ValueError) as exc:
                last_error = exc
                if attempt + 1 < max_attempts:
                    time.sleep(0.25 * (2 ** attempt))
        raise AIProviderError(str(last_error or "Groq request failed"))


class GeminiProvider(AIProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = "gemini-2.0-flash"):
        self.api_key = api_key
        self.model = model

    def generate_json(self, prompt: str, max_attempts: int = 3) -> dict[str, Any]:
        last_error: Exception | None = None
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        for attempt in range(max_attempts):
            try:
                response = httpx.post(
                    url,
                    params={"key": self.api_key},
                    json={
                        "contents": [{"parts": [{"text": prompt}]}],
                        "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
                    },
                    timeout=30,
                )
                if response.status_code >= 500 or response.status_code == 429:
                    raise httpx.HTTPStatusError("retryable provider error", request=response.request, response=response)
                response.raise_for_status()
                content = response.json()["candidates"][0]["content"]["parts"][0]["text"]
                data = json.loads(content)
                if not isinstance(data, dict):
                    raise ValueError("Provider returned a non-object JSON response")
                return data
            except (httpx.HTTPError, KeyError, IndexError, json.JSONDecodeError, ValueError) as exc:
                last_error = exc
                if attempt + 1 < max_attempts:
                    time.sleep(0.25 * (2 ** attempt))
        raise AIProviderError(str(last_error or "Gemini request failed"))


class AIProviderChain(AIProvider):
    name = "groq-gemini"

    def __init__(self, providers: list[AIProvider]):
        self.providers = providers

    def generate_json(self, prompt: str, max_attempts: int = 3) -> dict[str, Any]:
        last_error: Exception | None = None
        for provider in self.providers:
            try:
                return provider.generate_json(prompt, max_attempts=max_attempts)
            except AIProviderError as exc:
                last_error = exc
        raise AIProviderError(f"No AI provider succeeded: {last_error}")
