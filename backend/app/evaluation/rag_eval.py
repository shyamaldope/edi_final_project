"""RAG retrieval evaluation (SPEC §13 metric 7) on backend/eval/rag_questions.jsonl.

Corpus: the 8 synthetic GR PDFs, parsed and chunked with the ingestion code.
A retrieved passage is correct when it is from the right GR and page AND contains
the answer phrase (`marker`), so an empty "(page 2)" header chunk does not count.

Reported: Recall@5 and MRR for BM25, vector, hybrid (RRF) and hybrid + rerank, by
question style (English / code-mixed Marathi / pure Marathi / topic).

Embeddings are the offline mock (word hashing) unless EMBEDDING_PROVIDER is set, so
"vector" is close to word overlap here and cannot match Marathi words to English
text: pure-Marathi results show what a multilingual model must fix.
"""

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.evaluation import EvalResult, md_table
from app.llm.embeddings import get_embedder
from app.rag.corpus import synthetic_passages
from app.rag.search import Passage, SearchIndex

DATA = Path(__file__).resolve().parents[2] / "eval" / "rag_questions.jsonl"
METHODS = ["bm25", "vector", "hybrid_no_rerank", "hybrid"]


def load_questions() -> list[dict[str, Any]]:
    return [json.loads(line) for line in DATA.read_text("utf-8").splitlines() if line.strip()]


def is_answer(p: Passage, q: dict[str, Any]) -> bool:
    text = f"{p.section or ''} {p.text}".lower()
    return p.doc_id == q["doc_id"] and p.page in q["pages"] and q["marker"] in text


def ranked(index: SearchIndex, method: str, question: str) -> list[Passage]:
    if method == "hybrid_no_rerank":
        return [h.passage for h in index.hybrid(question, rerank=False)]
    return [h.passage for h in index.search(question, method, top_k=50)]  # type: ignore[arg-type]


def run() -> EvalResult:
    questions = load_questions()
    passages = synthetic_passages()
    index = SearchIndex(passages, get_embedder(get_settings()))
    recall: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0])
    rr: dict[tuple[str, str], float] = defaultdict(float)
    misses: list[dict[str, Any]] = []
    for q in questions:
        for method in METHODS:
            hits = ranked(index, method, q["question"])
            rank = next((i for i, p in enumerate(hits, start=1) if is_answer(p, q)), None)
            for style in (q["style"], "all"):
                recall[(method, style)][0] += int(rank is not None and rank <= 5)
                recall[(method, style)][1] += 1
                rr[(method, style)] += 1 / rank if rank else 0.0
            if method == "hybrid" and (rank is None or rank > 5):
                misses.append({"id": q["id"], "question": q["question"], "rank": rank})

    styles = ["all", "en", "code_mixed", "pure", "topic"]

    def r5(method: str, style: str) -> float:
        hit, n = recall[(method, style)]
        return hit / n if n else 0.0

    def mrr(method: str, style: str) -> float:
        n = recall[(method, style)][1]
        return rr[(method, style)] / n if n else 0.0

    rows = [[m] + [f"{r5(m, s):.2f} / {mrr(m, s):.2f}" for s in styles] for m in METHODS]
    provider = get_settings().embedding_provider
    md = (
        f"{len(questions)} questions over {len(passages)} passages of the 8 synthetic GRs. "
        f"Cells: **Recall@5 / MRR**. Embeddings: `{provider}`.\n\n"
        + md_table(["Method", "All", "English", "Code-mixed mr", "Pure Marathi", "Topic"], rows)
        + "\n\nHybrid = Reciprocal Rank Fusion of BM25 and vector; + rerank = boost by query-word "
        "coverage (a cross-encoder needs a model download). Every passage is indexed with its "
        "scheme name in en/mr/hi, which is why a pure-Marathi question that names the scheme "
        "still reaches the right GR (Recall@5). But its Marathi words ('उत्पन्नाची मर्यादा') "
        "cannot match the English GR sentence, so the right PAGE is ranked low (low MRR): "
        "that is the gap a multilingual embedding model (bge-m3 / multilingual-e5) is meant "
        "to close; the offline mock embedder is word hashing. The rerank is what makes "
        "hybrid beat plain RRF here. RAG is never used to decide eligibility."
    )
    data = {
        "questions": len(questions),
        "passages": len(passages),
        "embedding_provider": provider,
        "recall_at_5": {f"{m}/{s}": r5(m, s) for m in METHODS for s in styles},
        "mrr": {f"{m}/{s}": mrr(m, s) for m in METHODS for s in styles},
        "hybrid_misses": misses,
    }
    return EvalResult("rag", "RAG retrieval (synthetic GRs)", md, data)
