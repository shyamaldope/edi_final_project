"""DigiLocker Requester API client: OAuth 2.0 authorization code + PKCE (SPEC F18).

    1. authorize_url(): the browser goes to DigiLocker, the citizen logs in there and
       allows access (we never see their DigiLocker password).
    2. DigiLocker redirects back with ?code=...; exchange_code() swaps it (plus the
       PKCE verifier and our client secret) for an access token, server to server.
    3. issued_documents() and document_xml() read the citizen's issued documents.

The HTTP call is injectable (`Http`), so tests use the mock without a network.
"""

import base64
import hashlib
import json
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import Settings
from app.digilocker.mock_server import MOCK_CLIENT_ID

# (method, url, headers, body) -> (status code, response bytes)
Http = Callable[[str, str, dict[str, str], bytes | None], tuple[int, bytes]]


class DigiLockerError(Exception):
    """disabled | denied | token_failed | fetch_failed"""


def urllib_http(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> tuple[int, bytes]:
    request = Request(url, data=body, headers=headers, method=method)  # noqa: S310
    try:
        with urlopen(request, timeout=20) as response:  # noqa: S310 (configured base URL)
            return response.status, response.read()
    except HTTPError as exc:
        return exc.code, exc.read()


def pkce_pair() -> tuple[str, str]:
    """(verifier, S256 challenge) as in RFC 7636."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass
class DigiLockerClient:
    browser_base: str  # where the citizen's browser is sent
    server_base: str  # where this server calls the API
    client_id: str
    client_secret: str
    redirect_uri: str
    http: Http = urllib_http
    mock: bool = False

    def authorize_url(self, state: str, challenge: str) -> str:
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.client_id,
                "redirect_uri": self.redirect_uri,
                "state": state,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{self.browser_base}/public/oauth2/1/authorize?{query}"

    def exchange_code(self, code: str, verifier: str) -> str:
        body = urlencode(
            {
                "grant_type": "authorization_code",
                "code": code,
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "redirect_uri": self.redirect_uri,
                "code_verifier": verifier,
            }
        ).encode()
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        status, data = self.http("POST", f"{self.server_base}/public/oauth2/1/token", headers, body)
        if status != 200:
            raise DigiLockerError("token_failed")
        token: str = json.loads(data)["access_token"]
        return token

    def _get(self, token: str, path: str) -> bytes:
        headers = {"Authorization": f"Bearer {token}"}
        status, data = self.http("GET", f"{self.server_base}{path}", headers, None)
        if status != 200:
            raise DigiLockerError("fetch_failed")
        return data

    def issued_documents(self, token: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = json.loads(self._get(token, "/public/oauth2/2/files/issued"))[
            "items"
        ]
        return items

    def document_xml(self, token: str, uri: str) -> bytes:
        return self._get(token, f"/public/oauth2/1/xml/{uri}")


def make_client(settings: Settings, http: Http = urllib_http) -> DigiLockerClient:
    redirect = f"{settings.frontend_url}/api/digilocker/callback"
    if settings.digilocker_mode == "mock":
        return DigiLockerClient(
            browser_base=f"{settings.frontend_url}/api/mock-digilocker",
            server_base=f"{settings.api_internal_url}/api/mock-digilocker",
            client_id=MOCK_CLIENT_ID,
            client_secret="",
            redirect_uri=redirect,
            http=http,
            mock=True,
        )
    configured = settings.digilocker_base_url and settings.digilocker_client_id
    if settings.digilocker_mode == "real" and configured and settings.digilocker_client_secret:
        base = settings.digilocker_base_url.rstrip("/")
        return DigiLockerClient(
            browser_base=base,
            server_base=base,
            client_id=settings.digilocker_client_id,
            client_secret=settings.digilocker_client_secret,
            redirect_uri=redirect,
            http=http,
        )
    raise DigiLockerError("disabled")  # real mode without partner credentials, or "off"
