from __future__ import annotations

from sqlalchemy.orm import Session

from ...services import settings_service as ss
from .base import AIProvider, ProviderError
from .fallback import FallbackProvider
from .llama_cpp import LlamaCppProvider
from .ollama import OllamaProvider


def get_provider(db: Session) -> AIProvider:
    name = ss.get_setting(db, "ai_provider")
    endpoint, model, timeout = ss.get_setting(db, "ai_endpoint"), ss.get_setting(db, "ai_model"), float(ss.get_setting(db, "ai_timeout_seconds"))
    if name == "ollama": return OllamaProvider(endpoint, model, timeout)
    if name == "llama_cpp": return LlamaCppProvider(endpoint, model, timeout)
    return FallbackProvider()


__all__ = ["get_provider", "ProviderError", "FallbackProvider", "OllamaProvider", "LlamaCppProvider"]
