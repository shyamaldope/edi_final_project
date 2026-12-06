"""Import documents from DigiLocker (SPEC F18).

  GET  /api/digilocker/status     mode (mock | real | off) and whether it can be used
  POST /api/digilocker/start      student: returns the DigiLocker consent URL
  GET  /api/digilocker/callback   DigiLocker sends the browser back here with ?code

The callback is a browser redirect without our access token. The user and the PKCE
verifier travel in `state`, ENCRYPTED and time-limited (10 minutes) with the server
key, so nobody can read the verifier or forge a state for another user.
"""

import json
from typing import Annotated

from cryptography.fernet import Fernet, InvalidToken
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.documents import active_consent
from app.core.audit import record
from app.core.config import get_settings
from app.core.db import get_db
from app.core.deps import require_roles
from app.digilocker.client import DigiLockerError, Http, make_client, pkce_pair, urllib_http
from app.digilocker.importer import DOCTYPE_MAP, DigiLockerImportError, import_xml
from app.models import Role, User

router = APIRouter(prefix="/api/digilocker", tags=["digilocker"])
STATE_TTL_SECONDS = 600


def get_http() -> Http:
    """Replaced in tests with a function that calls the mock through the TestClient."""
    return urllib_http


def _fernet() -> Fernet:
    return Fernet(get_settings().storage_key.encode())


class Status(BaseModel):
    mode: str
    enabled: bool
    mock: bool


@router.get("/status", response_model=Status)
def status() -> Status:
    settings = get_settings()
    try:
        client = make_client(settings)
    except DigiLockerError:
        return Status(mode=settings.digilocker_mode, enabled=False, mock=False)
    return Status(mode=settings.digilocker_mode, enabled=True, mock=client.mock)


class StartOut(BaseModel):
    authorize_url: str


@router.post("/start", response_model=StartOut)
def start(
    user: User = Depends(require_roles(Role.STUDENT)), db: Session = Depends(get_db)
) -> StartOut:
    if active_consent(db, user.id, "check") is None:
        raise HTTPException(403, {"code": "consent_required"})
    try:
        client = make_client(get_settings())
    except DigiLockerError as exc:
        raise HTTPException(503, {"code": "digilocker_disabled"}) from exc
    verifier, challenge = pkce_pair()
    state = _fernet().encrypt(json.dumps({"uid": user.id, "v": verifier}).encode()).decode()
    return StartOut(authorize_url=client.authorize_url(state, challenge))


@router.get("/callback")
def callback(
    request: Request,
    state: str,
    code: Annotated[str | None, Query()] = None,
    error: Annotated[str | None, Query()] = None,
    db: Session = Depends(get_db),
    http: Http = Depends(get_http),
) -> RedirectResponse:
    settings = get_settings()
    back = f"{settings.frontend_url}/student?digilocker="
    try:
        data = json.loads(_fernet().decrypt(state.encode(), ttl=STATE_TTL_SECONDS))
    except (InvalidToken, ValueError):
        return RedirectResponse(back + "error", 303)
    if error or not code:
        return RedirectResponse(back + "denied", 303)
    user = db.get(User, int(data["uid"]))
    if user is None or user.role != Role.STUDENT:
        return RedirectResponse(back + "error", 303)
    imported = 0
    try:
        client = make_client(settings, http)
        token = client.exchange_code(code, data["v"])
        for item in client.issued_documents(token):
            if item.get("doctype") not in DOCTYPE_MAP:
                continue  # only the certificates schemes ask for
            xml = client.document_xml(token, item["uri"])
            if import_xml(db, user.id, xml, item.get("description") or item["doctype"]):
                imported += 1
    except (DigiLockerError, DigiLockerImportError, KeyError, ValueError):
        db.rollback()
        return RedirectResponse(back + "error", 303)
    record(db, "digilocker.import", actor_user_id=user.id,
           details={"imported": imported, "mock": client.mock}, request=request)  # fmt: skip
    db.commit()
    return RedirectResponse(f"{back}imported&count={imported}", 303)
