"""Text embeddings (SPEC §6). Phase 0 has only a deterministic mock.

MockEmbedder uses "feature hashing": each lower-cased word is hashed (SHA-256) to
one position of the vector, and that position gets +1. The vector is then scaled
to length 1. So:
  * the same text always gives the same vector (reproducible tests),
  * texts that share words get a higher cosine similarity, which makes RAG tests
    meaningful even offline.
The real multilingual model (bge-m3 / multilingual-e5) is added in Phase 7.
"""

import hashlib
import math
import re
from typing import Protocol

from app.core.config import Settings

# Python's \w misses Devanagari vowel signs and virama (e.g. the "ि" in "विद्या"),
# which would split Marathi/Hindi words into pieces; so the Devanagari block is
# added explicitly (without the danda punctuation U+0964/U+0965).
_WORD_RE = re.compile(r"[\w\u0900-\u0963\u0966-\u097F]+", re.UNICODE)


class Embedder(Protocol):
    dim: int

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class MockEmbedder:
    def __init__(self, dim: int = 1024) -> None:
        self.dim = dim

    def _embed_one(self, text: str) -> list[float]:
        vector = [0.0] * self.dim
        for word in _WORD_RE.findall(text.lower()):
            digest = hashlib.sha256(word.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dim
            vector[index] += 1.0
        norm = math.sqrt(sum(v * v for v in vector))
        return [v / norm for v in vector] if norm else vector

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def get_embedder(settings: Settings) -> Embedder:
    if settings.embedding_provider == "mock":
        return MockEmbedder(dim=settings.embedding_dim)
    raise ValueError(
        f"Embedding provider '{settings.embedding_provider}' arrives in Phase 7. "
        "Use EMBEDDING_PROVIDER=mock."
    )
