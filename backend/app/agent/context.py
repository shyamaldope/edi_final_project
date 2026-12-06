"""Builds the AssistantContext: ONE student's results + search indexes.

`context_for_user` (API) reads the database; `make_context` (tests, evaluation)
takes a profile and schemes directly, with no database.
"""

from datetime import date

from sqlalchemy.orm import Session

from app.agent.tools import AssistantContext
from app.consistency.checker import ConsistencyReport
from app.core.config import get_settings
from app.llm.embeddings import get_embedder
from app.rag.corpus import published_passages, scheme_passages
from app.rag.search import Passage, SearchIndex
from app.results.roadmap import build_roadmap
from app.results.service import complete_profile, sort_results, student_results
from app.rules.dsl import SchemeDSL
from app.rules.engine import evaluate_all
from app.rules.profile import Profile
from app.schemes.versioning import published_schemes


def make_context(
    schemes: list[SchemeDSL], profile: Profile, passages: list[Passage], as_of: date
) -> AssistantContext:
    embedder = get_embedder(get_settings())
    results = sort_results(evaluate_all(schemes, profile, as_of))
    report = ConsistencyReport(issues=[], profile=profile)
    return AssistantContext(
        as_of=as_of,
        schemes=schemes,
        profile=profile,
        results=results,
        roadmap=build_roadmap(schemes, profile, results, report, as_of, set()),
        gr_index=SearchIndex(passages, embedder),
        scheme_index=SearchIndex(scheme_passages(schemes), embedder),
    )


def context_for_user(db: Session, user_id: int, as_of: date | None = None) -> AssistantContext:
    today = as_of or date.today()
    res = student_results(db, user_id, today)
    schemes = published_schemes(db)
    embedder = get_embedder(get_settings())
    return AssistantContext(
        as_of=today,
        schemes=schemes,
        profile=complete_profile(res.consistency, res.answers),
        results=res.results,
        roadmap=res.roadmap,
        gr_index=SearchIndex(published_passages(db, schemes), embedder),
        scheme_index=SearchIndex(scheme_passages(schemes), embedder),
    )
