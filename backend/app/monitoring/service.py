"""Official-source monitoring: find new schemes and changes without manual data entry.

Pipeline (one scan):
  official sources (registry) -> fetch (automatic) or uploaded copy (manual)
  -> SHA-256 compare -> on change:
       * scheme list pages: diff the scheme titles -> "new scheme listed" events
       * scheme pages / GR / guideline PDFs: store the new copy and run the normal
         ingestion pipeline (parse -> LLM extraction -> 7 validation layers -> review
         task with a diff against the live version). Nothing is published until a
         reviewer approves it (CLAUDE.md rule 3); verified rules are never overwritten.
  -> manual sources not checked for MANUAL_CHECK_DAYS -> "manual check due" events
  -> admins are told when something needs action.

Fetch policy per source:
  * automatic: host is in INGEST_ALLOWED_HOSTS, not blocked, and robots.txt allows it.
  * manual: MahaDBT / myScheme / DigiLocker are never fetched by the app (CLAUDE.md
    rule 8), and other hosts until an admin allows them. An admin saves the page or PDF
    and uploads it here; the same change detection then runs on the uploaded copy.
With INGEST_ALLOWED_HOSTS empty (the default, mock mode) every source is manual, so
the app never touches the network unless configured to.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion import connectors
from app.ingestion.connectors import Fetcher, IngestError, RawDocument, http_fetch
from app.ingestion.pipeline import create_job, create_source
from app.models import MonitoredSource, ScanRun, SourceEvent, User
from app.models.base import utcnow
from app.models.user import Role
from app.notifications.notifier import Notifier, get_notifier, safe_email
from app.schemes.catalog import INVENTORY_PATH, REAL_DIR, load_scheme_files

MANUAL_CHECK_DAYS = 30
REEXTRACT_NOTE = "Re-extracted into a review task; the live rules stay until a reviewer approves."
# Scheme list pages watched for NEW schemes (from the inventory's `portals`).
LISTING_KEYS = {"MahaDBT 1.0": "listing_mahadbt", "National Scholarship Portal": "listing_nsp"}
LISTING_URLS = {
    "listing_mahadbt": "https://mahadbt.maharashtra.gov.in/",
    "listing_nsp": "https://scholarships.gov.in/All-Scholarships",
}
SCHEME_WORDS = re.compile(
    r"scholarship|scheme|yojana|yojna|fellowship|freeship|stipend|allowance|bhatta|adhichatra|reimbursement",
    re.I,
)


# ------------------------------------------------------------------ policy


def fetch_policy(url: str) -> tuple[str, str | None]:
    """("automatic", None) or ("manual", why)."""
    try:
        connectors.check_url_allowed(url)
    except IngestError as exc:
        message = str(exc)
        if "never fetched" in message:
            return "manual", "Never fetched by the app (MahaDBT/myScheme/DigiLocker rule)"
        return "manual", message
    return "automatic", None


def _aware(value: datetime | None) -> datetime | None:
    """SQLite returns naive datetimes; treat them as UTC."""
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


# ------------------------------------------------------------------ registry


def _kind_for(url: str) -> str:
    return "guideline_pdf" if url.lower().endswith(".pdf") else "scheme_page"


def sync_sources(db: Session) -> int:
    """Create/refresh the watched sources from the inventory and the real schemes.
    Never deletes a source (its history stays)."""
    inventory = yaml.safe_load(INVENTORY_PATH.read_text(encoding="utf-8"))
    wanted: dict[str, dict[str, Any]] = {}
    for portal in inventory.get("portals", []):
        key = LISTING_KEYS.get(portal["name"])
        if key:
            wanted[key] = {
                "name": f"Scheme list: {portal['name']}",
                "url": LISTING_URLS[key],
                "portal": portal["name"],
                "kind": "listing",
            }
    for entry in inventory["schemes"]:
        if not entry.get("url") or entry["status"] == "out_of_scope":
            continue
        key = f"inv_{entry['key']}"
        wanted[key] = {
            "name": entry["name"],
            "url": entry["url"],
            "portal": entry.get("portal", "MahaDBT"),
            "kind": _kind_for(entry["url"]),
            "scheme_id": entry.get("scheme_id"),
            "inventory_status": entry["status"],
        }
    for scheme in load_scheme_files(REAL_DIR):
        for src in scheme.sources:
            if src.url and src.url.lower().endswith(".pdf"):
                wanted[f"src_{src.doc_id}"[:120]] = {
                    "name": f"GR for {scheme.name.en}",
                    "url": src.url,
                    "portal": "MahaDBT",
                    "kind": "gr_pdf",
                    "scheme_id": scheme.scheme_id,
                    "inventory_status": "verified",
                }
    existing = {s.key: s for s in db.scalars(select(MonitoredSource))}
    created = 0
    for key, values in wanted.items():
        row = existing.get(key)
        if row is None:
            db.add(MonitoredSource(key=key, **values))
            created += 1
        else:
            for name, value in values.items():
                setattr(row, name, value)
    db.flush()
    return created


# ------------------------------------------------------------------ content


def page_text(data: bytes) -> str:
    """Visible text of an HTML page (or the text itself)."""
    text = data.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", "\n", text)
    return html.unescape(text)


def extract_items(data: bytes) -> list[str]:
    """Scheme titles on a list page: short lines that name a scheme."""
    if data.startswith(b"%PDF-"):
        return []
    items = set()
    for line in page_text(data).splitlines():
        line = " ".join(line.split())
        if 12 <= len(line) <= 250 and SCHEME_WORDS.search(line):
            items.add(line)
    return sorted(items)


def _event(
    db: Session,
    source: MonitoredSource,
    scan: ScanRun,
    kind: str,
    title: str,
    detail: dict[str, Any] | None = None,
    resolved: bool = False,
) -> SourceEvent:
    event = SourceEvent(
        source_id=source.id,
        scan_id=scan.id,
        kind=kind,
        title=title[:500],
        detail=detail,
        resolved_at=utcnow() if resolved else None,
        resolution="informational" if resolved else None,
    )
    db.add(event)
    db.flush()
    return event


def check_content(
    db: Session,
    source: MonitoredSource,
    raw: RawDocument,
    scan: ScanRun,
    user_id: int | None = None,
) -> list[SourceEvent]:
    """Compare a fresh copy with the last one and record what changed."""
    now = utcnow()
    source.last_checked_at = now
    source.last_error = None
    source.consecutive_failures = 0
    scan.checked += 1
    events: list[SourceEvent] = []
    first = source.last_sha256 is None
    if not first and raw.sha256 == source.last_sha256:
        return events
    old_hash = source.last_sha256
    source.last_sha256 = raw.sha256
    if first:
        if source.kind == "listing":
            source.last_items = extract_items(raw.data)
        events.append(
            _event(
                db,
                source,
                scan,
                "first_snapshot",
                f"First copy stored: {source.name}",
                {"sha256": raw.sha256},
                resolved=True,
            )
        )
        return events

    source.last_changed_at = now
    scan.changed += 1
    if source.kind == "listing":
        before = set(source.last_items or [])
        after = extract_items(raw.data)
        source.last_items = after
        for title in sorted(set(after) - before):
            scan.new_items += 1
            events.append(
                _event(
                    db,
                    source,
                    scan,
                    "new_item",
                    f"New on the list: {title}",
                    {"item": title, "portal": source.portal},
                )
            )
        for title in sorted(before - set(after)):
            events.append(
                _event(
                    db,
                    source,
                    scan,
                    "removed_item",
                    f"No longer listed: {title}",
                    {"item": title, "portal": source.portal},
                )
            )
        return events

    # A scheme page / GR / guideline changed: re-extract into a review task.
    stored = create_source(
        db,
        raw,
        origin="url" if raw.url else "upload",
        doc_id=f"monitor_{source.key}"[:120],
        scheme_id=source.scheme_id,
        title=source.name[:300],
        user_id=user_id,
    )
    job = create_job(db, stored, user_id)
    event = _event(
        db,
        source,
        scan,
        "changed",
        f"Content changed: {source.name}",
        {
            "old_sha256": old_hash,
            "new_sha256": raw.sha256,
            "scheme_id": source.scheme_id,
            "note": REEXTRACT_NOTE,
        },
    )
    event.ingestion_job_id = job.id
    events.append(event)
    return events


# ------------------------------------------------------------------ scans


def _start(db: Session, trigger: str) -> ScanRun:
    scan = ScanRun(trigger=trigger, started_at=utcnow())
    db.add(scan)
    db.flush()
    return scan


def _open_event(db: Session, source: MonitoredSource, kind: str) -> SourceEvent | None:
    return db.scalar(
        select(SourceEvent).where(
            SourceEvent.source_id == source.id,
            SourceEvent.kind == kind,
            SourceEvent.resolved_at.is_(None),
        )
    )


def run_scan(db: Session, fetch: Fetcher = http_fetch, trigger: str = "scheduled") -> ScanRun:
    sync_sources(db)
    scan = _start(db, trigger)
    due_before = utcnow() - timedelta(days=MANUAL_CHECK_DAYS)
    for source in db.scalars(select(MonitoredSource).order_by(MonitoredSource.id)):
        policy, why = fetch_policy(source.url)
        if policy == "manual":
            checked = _aware(source.last_checked_at)
            if (checked is None or checked < due_before) and not _open_event(
                db, source, "manual_check_due"
            ):
                scan.manual_due += 1
                _event(
                    db,
                    source,
                    scan,
                    "manual_check_due",
                    f"Check manually and upload a copy: {source.name}",
                    {"why": why},
                )
            continue
        try:
            raw = connectors.from_url(source.url, fetch)
        except IngestError as exc:
            scan.errors += 1
            source.last_error = str(exc)
            source.consecutive_failures += 1
            if not _open_event(db, source, "error"):
                _event(
                    db,
                    source,
                    scan,
                    "error",
                    f"Could not fetch: {source.name}",
                    {"error": str(exc)},
                )
            continue
        check_content(db, source, raw, scan)
    return _finish(db, scan)


def upload_copy(
    db: Session, source: MonitoredSource, data: bytes, filename: str | None, user_id: int | None
) -> tuple[ScanRun, list[SourceEvent]]:
    """A manual check: an admin saved the official page/PDF and uploads it."""
    raw = connectors.from_upload(data, filename)
    scan = _start(db, "upload")
    events = check_content(db, source, raw, scan, user_id)
    for open_due in db.scalars(
        select(SourceEvent).where(
            SourceEvent.source_id == source.id,
            SourceEvent.kind == "manual_check_due",
            SourceEvent.resolved_at.is_(None),
        )
    ):
        open_due.resolved_at = utcnow()
        open_due.resolved_by_id = user_id
        open_due.resolution = "copy uploaded"
    return _finish(db, scan), events


def _finish(db: Session, scan: ScanRun) -> ScanRun:
    scan.finished_at = utcnow()
    db.flush()
    return scan


def notify_admins(db: Session, scan: ScanRun, notifier: Notifier | None = None) -> int:
    """Tell super admins and reviewers when a scan found something to act on."""
    if not (scan.changed or scan.new_items or scan.errors):
        return 0
    notifier = notifier or get_notifier()
    staff = db.scalars(
        select(User).where(
            User.role.in_([Role.SUPER_ADMIN, Role.REVIEWER]), User.is_active.is_(True)
        )
    )
    subject = (
        f"Scheme sources: {scan.changed} changed, {scan.new_items} new schemes listed, "
        f"{scan.errors} failed"
    )
    body = (
        "Open Admin -> Source monitoring to review the detected changes. "
        "Nothing was published automatically."
    )
    sent = 0
    for user in staff:
        try:
            notifier.send(safe_email(user.email, subject, body))
            sent += 1
        except OSError:
            continue
    return sent


def resolve_event(db: Session, event: SourceEvent, user_id: int, resolution: str) -> SourceEvent:
    event.resolved_at = utcnow()
    event.resolved_by_id = user_id
    event.resolution = resolution[:300]
    db.flush()
    return event


def source_alerts(db: Session, scheme_id: str) -> list[SourceEvent]:
    """Open 'content changed' events for a scheme: shown to students as a warning
    that the official page changed and our rules are being re-checked."""
    return list(
        db.scalars(
            select(SourceEvent)
            .join(MonitoredSource)
            .where(
                MonitoredSource.scheme_id == scheme_id,
                SourceEvent.kind == "changed",
                SourceEvent.resolved_at.is_(None),
            )
        )
    )
