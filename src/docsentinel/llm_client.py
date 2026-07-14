"""Thin, pluggable LLM client used by staleness_checker and doc_repair.

Ships two real backends (Anthropic Claude, OpenAI GPT-4o) plus a
`FakeLLMClient` for tests/dry-runs so the pipeline never needs a live API key
just to be exercised in CI unit tests.
"""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod


class LLMClient(ABC):
    @abstractmethod
    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        """Return the raw text response for a single-turn prompt."""
        ...

    def complete_json(self, system: str, user: str, max_tokens: int = 1024) -> dict:
        """Convenience wrapper that expects (and strips fences from) JSON."""
        raw = self.complete(system, user, max_tokens=max_tokens)
        cleaned = raw.strip()
        if cleaned.startswith("```"):
            cleaned = cleaned.strip("`")
            if cleaned.startswith("json"):
                cleaned = cleaned[4:]
        return json.loads(cleaned.strip())


class AnthropicClient(LLMClient):
    def __init__(self, model: str = "claude-sonnet-4-6", api_key: str | None = None):
        self.model = model
        self.api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        import anthropic  # optional dep, imported lazily

        client = anthropic.Anthropic(api_key=self.api_key)
        resp = client.messages.create(
            model=self.model,
            max_tokens=max_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return "".join(block.text for block in resp.content if block.type == "text")


class OpenAIClient(LLMClient):
    def __init__(self, model: str = "gpt-4o", api_key: str | None = None):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        from openai import OpenAI  # optional dep, imported lazily

        client = OpenAI(api_key=self.api_key)
        resp = client.chat.completions.create(
            model=self.model,
            max_tokens=max_tokens,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
        )
        return resp.choices[0].message.content or ""


class FakeLLMClient(LLMClient):
    """Deterministic stand-in for tests and offline dry-runs.

    Takes a callable so tests can script exactly what "the model" says
    without hitting the network.
    """

    def __init__(self, responder=None):
        self.responder = responder or (lambda system, user: "{}")
        self.calls: list[tuple[str, str]] = []

    def complete(self, system: str, user: str, max_tokens: int = 1024) -> str:
        self.calls.append((system, user))
        return self.responder(system, user)


def get_default_client(provider: str | None = None) -> LLMClient:
    provider = provider or os.environ.get("DOCSENTINEL_LLM_PROVIDER", "anthropic")
    if provider == "anthropic" and os.environ.get("ANTHROPIC_API_KEY"):
        return AnthropicClient()
    if provider == "openai" and os.environ.get("OPENAI_API_KEY"):
        return OpenAIClient()
    raise RuntimeError(
        "No LLM provider configured. Set ANTHROPIC_API_KEY or OPENAI_API_KEY, "
        "or pass an explicit LLMClient instance (e.g. FakeLLMClient for tests)."
    )
