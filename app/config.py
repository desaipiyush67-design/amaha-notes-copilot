"""Settings from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    llm_provider: str = field(default_factory=lambda: os.getenv("LLM_PROVIDER", "mock").lower())
    llm_base_url: str = field(default_factory=lambda: os.getenv("LLM_BASE_URL", "https://api.openai.com/v1"))
    llm_api_key: str = field(default_factory=lambda: os.getenv("LLM_API_KEY", ""))
    llm_model: str = field(default_factory=lambda: os.getenv("LLM_MODEL", "gpt-4o-mini"))
    access_token: str = field(default_factory=lambda: os.getenv("APP_ACCESS_TOKEN", ""))
    note_ttl_seconds: int = field(default_factory=lambda: int(os.getenv("NOTE_TTL_SECONDS", "1800")))
    max_chars: int = field(default_factory=lambda: int(os.getenv("MAX_TRANSCRIPT_CHARS", "40000")))
    rate_limit_per_min: int = field(default_factory=lambda: int(os.getenv("RATE_LIMIT_PER_MIN", "20")))


def get_provider(s: Settings):
    from .llm import MockProvider, OpenAICompatProvider
    if s.llm_provider == "mock":
        return MockProvider()
    if s.llm_provider in ("openai", "openai-compatible"):
        return OpenAICompatProvider(s.llm_base_url, s.llm_api_key, s.llm_model)
    raise ValueError(f"Unknown LLM_PROVIDER {s.llm_provider!r} (use 'mock' or 'openai')")
