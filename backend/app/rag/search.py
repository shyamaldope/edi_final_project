"""Hybrid search over GR passages (SPEC §6): BM25 + vector + rerank.

* BM25 (Okapi, k1=1.5, b=0.75): exact words; good for numbers and scheme terms.
* Vector: cosine similarity of embeddings (EMBEDDING_PROVIDER; the offline mock is
  word hashing, the real multilingual model is bge-m3 / multilingual-e5).
* Hybrid: Reciprocal Rank Fusion of both lists (score = sum 1/(60 + rank)), then a
  light rerank by how many DIFFERENT query words a passage contains (a stand-in for a
  cross-encoder reranker, which needs a model download).

The corpus is small (passages of published GRs), so search runs in Python; on
PostgreSQL the vector part could move to pgvector without changing callers.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from app.llm.embeddings import Embedder, cosine

Method = Literal["bm25", "vector", "hybrid"]
# Python's \w misses Devanagari vowel signs and virama (e.g. the "ि" in "विद्या"),
# which would split Marathi/Hindi words into pieces; so the Devanagari block is
# added explicitly (without the danda punctuation U+0964/U+0965).
_WORD = re.compile(r"[\w\u0900-\u0963\u0966-\u097F]+", re.UNICODE)
# Very common words that carry no meaning for search (en + a few mr/hi).
STOPWORDS = {
    "the", "a", "an", "of", "for", "to", "in", "is", "are", "be", "must", "and", "or",
    "what", "which", "who", "how", "does", "do", "i", "my", "me", "this", "that", "on",
    "with", "by", "at", "it", "can", "per", "under", "scheme", "schemes", "gr",
    "आहे", "का", "काय", "मी", "माझी", "माझे", "या", "व", "हे", "है", "की", "के", "में", "क्या",
}  # fmt: skip


def tokens(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in STOPWORDS]


@dataclass
class Passage:
    id: str  # stable id, e.g. "gr_syn_obc_tuition_support#2#1"
    doc_id: str
    scheme_id: str | None
    page: int
    section: str | None
    text: str
    title: str = ""  # the scheme/GR name, indexed with every passage of that GR
    embedding: list[float] | None = None
    _tokens: list[str] = field(default_factory=list, repr=False)


@dataclass
class Hit:
    passage: Passage
    score: float
    method: Method


class SearchIndex:
    def __init__(self, passages: list[Passage], embedder: Embedder) -> None:
        self.passages = passages
        self.embedder = embedder
        for p in passages:
            # "Contextual header": a page that only says "income must be <= Rs. X"
            # is findable by the scheme's name because the title is indexed with it.
            indexed = f"{p.title}. {p.section or ''}. {p.text}"
            p._tokens = tokens(indexed)
            if p.embedding is None or p.title:
                p.embedding = embedder.embed([indexed])[0]
        self.avg_len = sum(len(p._tokens) for p in passages) / max(len(passages), 1)
        df: Counter[str] = Counter()
        for p in passages:
            df.update(set(p._tokens))
        n = len(passages)
        self.idf = {w: math.log(1 + (n - c + 0.5) / (c + 0.5)) for w, c in df.items()}

    # -------------------------------------------------------------- single methods

    def bm25(self, query: str, k1: float = 1.5, b: float = 0.75) -> list[Hit]:
        terms = tokens(query)
        hits = []
        for p in self.passages:
            counts = Counter(p._tokens)
            norm = k1 * (1 - b + b * len(p._tokens) / max(self.avg_len, 1))
            score = sum(
                self.idf.get(t, 0.0) * counts[t] * (k1 + 1) / (counts[t] + norm)
                for t in terms
                if counts[t]
            )
            if score > 0:
                hits.append(Hit(p, score, "bm25"))
        return sorted(hits, key=lambda h: -h.score)

    def vector(self, query: str) -> list[Hit]:
        q = self.embedder.embed([query])[0]
        hits = [Hit(p, cosine(q, p.embedding or []), "vector") for p in self.passages]
        return sorted([h for h in hits if h.score > 0], key=lambda h: -h.score)

    def hybrid(self, query: str, k: int = 60, rerank: bool = True) -> list[Hit]:
        fused: dict[str, float] = {}
        by_id = {p.id: p for p in self.passages}
        for ranked in (self.bm25(query), self.vector(query)):
            for rank, hit in enumerate(ranked, start=1):
                fused[hit.passage.id] = fused.get(hit.passage.id, 0.0) + 1 / (k + rank)
        hits = [Hit(by_id[pid], score, "hybrid") for pid, score in fused.items()]
        if rerank:
            terms = set(tokens(query))
            for hit in hits:
                coverage = len(terms & set(hit.passage._tokens)) / max(len(terms), 1)
                hit.score *= 1 + coverage  # passages with more of the query words first
        return sorted(hits, key=lambda h: -h.score)

    def search(
        self, query: str, method: Method = "hybrid", top_k: int = 5, scheme_id: str | None = None
    ) -> list[Hit]:
        if method == "bm25":
            hits = self.bm25(query)
        elif method == "vector":
            hits = self.vector(query)
        else:
            hits = self.hybrid(query)
        if scheme_id:
            hits = [h for h in hits if h.passage.scheme_id == scheme_id]
        return hits[:top_k]
