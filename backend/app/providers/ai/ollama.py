from __future__ import annotations

import httpx

from .base import GeneratedMetadata, MetadataContext, Preferences, ProviderError, ProviderStatus, build_prompt, extract_json, from_json


class OllamaProvider:
    name = "ollama"

    def __init__(self, endpoint: str, model: str, timeout: float = 120.0, transport: httpx.BaseTransport | None = None) -> None:
        self.endpoint, self.model, self.timeout = endpoint.rstrip("/"), model, timeout
        self._transport = transport

    def _client(self, timeout: float | None = None) -> httpx.Client:
        return httpx.Client(timeout=timeout or self.timeout, transport=self._transport)

    def health(self) -> ProviderStatus:
        try:
            with self._client(5) as c:
                r = c.get(f"{self.endpoint}/api/tags"); r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
        except Exception as e:  # noqa: BLE001
            return ProviderStatus(self.name, False, f"Ollama is not reachable at {self.endpoint} ({type(e).__name__}).")
        if not models: return ProviderStatus(self.name, False, "Ollama is running but has no models installed.", [])
        if self.model and self.model not in models: return ProviderStatus(self.name, False, f"Model '{self.model}' is not installed in Ollama.", models)
        return ProviderStatus(self.name, True, "Ollama is ready.", models)

    def generate_metadata(self, ctx: MetadataContext, prefs: Preferences) -> GeneratedMetadata:
        if not self.model: raise ProviderError("No Ollama model is selected.")
        prompt = build_prompt(ctx, prefs)
        body = {"model": self.model, "stream": False, "format": "json", "messages": [{"role": "user", "content": prompt}],
                "options": {"temperature": prefs.temperature, "num_predict": prefs.max_tokens}}
        try:
            with self._client() as c:
                r = c.post(f"{self.endpoint}/api/chat", json=body); r.raise_for_status()
            text = r.json()["message"]["content"]
        except httpx.HTTPError as e:
            raise ProviderError(f"Ollama request failed ({type(e).__name__}).") from e
        except (KeyError, ValueError) as e:
            raise ProviderError("Unexpected Ollama response.") from e
        return from_json(extract_json(text), self.name, self.model, prompt)
