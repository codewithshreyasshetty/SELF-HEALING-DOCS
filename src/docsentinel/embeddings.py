"""Pluggable embedding backends used to link doc sections <-> code chunks.

Production default: OpenAI `text-embedding-3-small` (matches the project
spec). A dependency-free `HashingEmbedder` is included so the rest of the
pipeline (and the test suite) can run without any API key or network access —
useful in CI dry-runs and offline development.
"""

from __future__ import annotations

import math
import os
import re
from abc import ABC, abstractmethod

TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class Embedder(ABC):
    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        ...


class HashingEmbedder(Embedder):
    """Deterministic, dependency-free bag-of-words embedding.

    Not as semantically rich as a real embedding model, but good enough to
    unit-test the linking logic and to run in environments with no LLM
    provider configured. Swap in OpenAIEmbedder for real use.
    """

    def __init__(self, dims: int = 256):
        self.dims = dims

    def _embed_one(self, text: str) -> list[float]:
        vec = [0.0] * self.dims
        tokens = TOKEN_RE.findall(text.lower())
        # split CamelCase / snake_case into sub-tokens too
        sub_tokens = []
        for t in tokens:
            sub_tokens.extend(re.findall(r"[a-z0-9]+", t))
        for tok in tokens + sub_tokens:
            idx = hash(tok) % self.dims
            vec[idx] += 1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


class OpenAIEmbedder(Embedder):
    """Wraps OpenAI's `text-embedding-3-small`. Requires `openai` + API key."""

    def __init__(self, model: str = "text-embedding-3-small", api_key: str | None = None):
        self.model = model
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY")

    def embed(self, texts: list[str]) -> list[list[float]]:
        from openai import OpenAI  # imported lazily so it's an optional dep

        client = OpenAI(api_key=self.api_key)
        resp = client.embeddings.create(model=self.model, input=texts)
        return [d.embedding for d in resp.data]


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a)) or 1.0
    norm_b = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (norm_a * norm_b)


def get_default_embedder() -> Embedder:
    """Chooses OpenAI if a key is configured, else falls back to hashing."""
    if os.environ.get("OPENAI_API_KEY"):
        try:
            return OpenAIEmbedder()
        except Exception:
            pass
    return HashingEmbedder()
