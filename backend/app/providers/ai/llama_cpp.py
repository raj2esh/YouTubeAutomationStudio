from __future__ import annotations

import httpx

from .base import GeneratedMetadata, MetadataContext, Preferences, ProviderError, ProviderStatus, build_prompt, extract_json, from_json


class LlamaCppProvider:
    """llama.cpp `llama-server` (or any OpenAI-compatible local endpoint serving a GGUF model)."""
    name = "llama_cpp"

    def __init__(self, endpoint: str, model: str = "", timeout: float = 120.0, transport: httpx.BaseTransport | None = None) -> None:
        self.endpoint, self.model, self.timeout = endpoint.rstrip("/"), model, timeout
        self._transport = transport

    def _client(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(timeout=timeout or self.timeout, transport=self._transport)

    def health(self) -> ProviderStatus:
        try:
            with self._client(5) as c:
                r = c.get(f"{self.endpoint}/v1/models"); r.raise_for_status()
            models = [m.get("id", "") for m in r.json().get("data", [])]
            return ProviderStatus(self.name, True, "llama.cpp server is ready.", [m for m in models if m])
        except Exception as e:  # noqa: BLE001
            return ProviderStatus(self.name, False, f"No llama.cpp server at {self.endpoint} ({type(e).__name__}).")

    def generate_metadata(self, ctx: MetadataContext, prefs: Preferences) -> GeneratedMetadata:
        prompt = build_prompt(ctx, prefs)
        body = {"model": self.model or "local", "temperature": prefs.temperature, "max_tokens": prefs.max_tokens, "messages": [{"role": "user", "content": prompt}]}
        try:
            with self._client() as c:
                r = c.post(f"{self.endpoint}/v1/chat/completions", json=body); r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
        except httpx.HTTPError as e:
            raise ProviderError(f"llama.cpp request failed ({type(e).__name__}).") from e
        except (KeyError, IndexError, ValueError) as e:
            raise ProviderError("Unexpected llama.cpp response.") from e
        return from_json(extract_json(text), self.name, self.model or "local", prompt)
