"""Ways a GR gets into the system (SPEC F15): manual upload, URL fetch, bulk CSV.

Safety rules:
* URL fetch only works for hosts in INGEST_ALLOWED_HOSTS (empty = off).
* MahaDBT, myScheme and DigiLocker are ALWAYS refused, even if allow-listed
  (CLAUDE.md rule 8: never scrape or automate them).
* robots.txt is respected; only http(s); size limit; only PDF or plain text.
"""

import csv
import hashlib
import io
import urllib.robotparser
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from app.core.config import get_settings

USER_AGENT = "EDI-Eligibility-Assistant-GR-Fetcher/0.1 (student project)"
# Suffix match: "mahadbt.maharashtra.gov.in" also blocks "x.mahadbt.maharashtra.gov.in".
BLOCKED_HOSTS = ("mahadbt.maharashtra.gov.in", "myscheme.gov.in", "digilocker.gov.in",
                 "digitallocker.gov.in", "api.digitallocker.gov.in")  # fmt: skip
BLOCKED_KEYWORDS = ("mahadbt", "myscheme", "digilocker", "digitallocker")


class IngestError(Exception):
    """Refused or failed input. The message is safe to show to an admin."""


@dataclass
class RawDocument:
    data: bytes
    mime: str
    filename: str | None
    url: str | None
    sha256: str


def sniff_mime(data: bytes) -> str:
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    try:
        data[:4096].decode("utf-8")
    except UnicodeDecodeError as exc:
        raise IngestError("Only PDF or UTF-8 text GRs are accepted") from exc
    return "text/plain"


def _make_raw(data: bytes, filename: str | None, url: str | None) -> RawDocument:
    limit = get_settings().ingest_max_mb * 1024 * 1024
    if not data:
        raise IngestError("The file is empty")
    if len(data) > limit:
        raise IngestError(f"The file is larger than {get_settings().ingest_max_mb} MB")
    return RawDocument(data, sniff_mime(data), filename, url, hashlib.sha256(data).hexdigest())


def from_upload(data: bytes, filename: str | None) -> RawDocument:
    return _make_raw(data, filename, None)


def check_url_allowed(url: str) -> str:
    """Return the host if `url` may be fetched, else raise IngestError."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise IngestError("Only http(s) URLs can be fetched")
    host = (parsed.hostname or "").lower()
    if not host:
        raise IngestError("The URL has no host")
    if any(host == b or host.endswith("." + b) for b in BLOCKED_HOSTS) or any(
        k in host for k in BLOCKED_KEYWORDS
    ):
        raise IngestError(f"{host} is never fetched (MahaDBT/myScheme/DigiLocker rule)")
    allowed = get_settings().ingest_allowed_host_list
    if not any(host == a or host.endswith("." + a) for a in allowed):
        raise IngestError(f"{host} is not in INGEST_ALLOWED_HOSTS")
    return host


# (url) -> bytes. Replaced in tests so no network is used.
Fetcher = Callable[[str], bytes]


def http_fetch(url: str) -> bytes:
    limit = get_settings().ingest_max_mb * 1024 * 1024
    request = Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310 (scheme checked)
    with urlopen(request, timeout=30) as response:  # noqa: S310
        data: bytes = response.read(limit + 1)
    return data


def robots_allows(url: str, fetch: Fetcher) -> bool:
    parsed = urlparse(url)
    robots_url = f"{parsed.scheme}://{parsed.netloc}/robots.txt"
    parser = urllib.robotparser.RobotFileParser()
    try:
        parser.parse(fetch(robots_url).decode("utf-8", errors="replace").splitlines())
    except Exception:  # noqa: BLE001 (no robots.txt = no restrictions, as crawlers assume)
        return True
    return parser.can_fetch(USER_AGENT, url)


def from_url(url: str, fetch: Fetcher = http_fetch) -> RawDocument:
    check_url_allowed(url)
    if not robots_allows(url, fetch):
        raise IngestError("robots.txt does not allow fetching this URL")
    try:
        data = fetch(url)
    except IngestError:
        raise
    except Exception as exc:  # noqa: BLE001 (network errors vary; report them plainly)
        raise IngestError(f"Fetch failed: {type(exc).__name__}") from exc
    name = Path(urlparse(url).path).name or None
    return _make_raw(data, name, url)


@dataclass
class CsvRow:
    doc_id: str
    scheme_id: str | None
    title: str | None
    location: str  # URL, or a file name inside the import folder
    synthetic: bool


CSV_COLUMNS = ("doc_id", "scheme_id", "title", "location", "synthetic")


def parse_csv(text: str) -> list[CsvRow]:
    reader = csv.DictReader(io.StringIO(text))
    missing = {"doc_id", "location"} - set(reader.fieldnames or [])
    if missing:
        raise IngestError(f"CSV is missing columns: {', '.join(sorted(missing))}")
    rows = []
    for number, row in enumerate(reader, start=2):
        if not (row.get("doc_id") or "").strip() or not (row.get("location") or "").strip():
            raise IngestError(f"CSV line {number}: doc_id and location are required")
        rows.append(
            CsvRow(
                doc_id=row["doc_id"].strip(),
                scheme_id=(row.get("scheme_id") or "").strip() or None,
                title=(row.get("title") or "").strip() or None,
                location=row["location"].strip(),
                synthetic=(row.get("synthetic") or "").strip().lower() in ("1", "true", "yes"),
            )
        )
    return rows


def load_csv_row(row: CsvRow, import_dir: Path | None, fetch: Fetcher = http_fetch) -> RawDocument:
    """A CSV row points to a URL or (CLI only) a file inside `import_dir`."""
    if row.location.startswith(("http://", "https://")):
        return from_url(row.location, fetch)
    if import_dir is None:
        raise IngestError(f"{row.doc_id}: local paths are only allowed from the CLI import")
    path = (import_dir / row.location).resolve()
    if not path.is_relative_to(import_dir.resolve()) or not path.is_file():
        raise IngestError(f"{row.doc_id}: file not found inside the import folder")
    return _make_raw(path.read_bytes(), path.name, None)
