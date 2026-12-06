"""Assistant API (SPEC F11) and semantic scheme search (SPEC §6).

* POST /api/assistant/chat   student only: the agent answers from THIS student's
  results and the published GRs. The question text is not stored; the audit log
  keeps only which tools ran and which guardrail fired.
* GET  /api/search/schemes   any logged-in user: "scholarship for girls in engineering".
"""

from datetime import date

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.context import context_for_user
from app.agent.orchestrator import ChatReply, chat, default_client
from app.core.audit import record
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import get_current_user, require_roles
from app.llm.client import db_call_logger
from app.llm.embeddings import get_embedder
from app.models import Role, User
from app.rag.corpus import scheme_passages
from app.rag.search import SearchIndex
from app.schemes.versioning import published_schemes

router = APIRouter(prefix="/api", tags=["assistant"])
student = require_roles(Role.STUDENT)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


@router.post("/assistant/chat", response_model=ChatReply)
def assistant_chat(
    body: ChatRequest,
    request: Request,
    as_of: date | None = None,
    user: User = Depends(student),
    db: Session = Depends(get_db),
) -> ChatReply:
    ctx = context_for_user(db, user.id, as_of)
    reply = chat(body.message, ctx, default_client(db_call_logger(db)))
    record(
        db,
        "assistant.chat",
        actor_user_id=user.id,
        details={"tools": [c.tool for c in reply.tool_calls], "guardrail": reply.guardrail},
        request=request,
    )
    return reply


class SchemeHit(BaseModel):
    scheme_id: str
    name: dict[str, str]
    benefit: str
    score: float


@router.get("/search/schemes", response_model=list[SchemeHit])
def search_schemes(
    q: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)
) -> list[SchemeHit]:
    schemes = {s.scheme_id: s for s in published_schemes(db)}
    index = SearchIndex(scheme_passages(list(schemes.values())), get_embedder(get_settings()))
    hits = []
    for h in index.search(q[:300], "hybrid", top_k=5):
        s = schemes[h.passage.scheme_id or ""]
        hits.append(
            SchemeHit(
                scheme_id=s.scheme_id,
                name={k: v for k, v in s.name.model_dump().items() if v},
                benefit=s.benefit.description.en,
                score=round(h.score, 4),
            )
        )
    return hits
