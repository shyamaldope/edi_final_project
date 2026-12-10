"""Official-source monitoring: policy, change detection, new-scheme detection, manual
checks, review routing (never auto-publish) and the admin API roles.

All fetching uses a fake fetcher: no network in tests (CLAUDE.md rule 7)."""

from collections.abc import Iterator

import pytest
import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import IngestionJob, MonitoredSource, Role, SourceEvent
from app.monitoring.service import (
    check_content,
    extract_items,
    fetch_policy,
    run_scan,
    source_alerts,
    sync_sources,
    upload_copy,
)
from app.schemes.catalog import INVENTORY_PATH
from app.schemes.versioning import published_schemes
from tests.conftest import auth_header, login, make_user

TEST_HOST = "https://gr.example.test"


@pytest.fixture
def allow_test_host(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # MahaDBT is in the allow-list on purpose: it must STILL be refused (rule 8).
    monkeypatch.setenv("INGEST_ALLOWED_HOSTS", "gr.example.test,mahadbt.maharashtra.gov.in")
    get_settings.cache_clear()
    yield
    monkeypatch.delenv("INGEST_ALLOWED_HOSTS")
    get_settings.cache_clear()


def _listing(*titles: str) -> bytes:
    rows = "".join(f"<li><a href='#'>{t}</a></li>" for t in titles)
    return f"<html><body><h1>All schemes</h1><ul>{rows}</ul></body></html>".encode()


def _test_source(
    db: Session, kind: str = "listing", scheme_id: str | None = None
) -> MonitoredSource:
    source = MonitoredSource(
        key=f"test_{kind}",
        name=f"Test {kind}",
        url=f"{TEST_HOST}/{kind}.html",
        portal="Test portal",
        kind=kind,
        scheme_id=scheme_id,
    )
    db.add(source)
    db.flush()
    return source


# ------------------------------------------------------------------ policy


def test_portals_under_rule_8_are_never_fetched_even_if_allow_listed(
    allow_test_host: None,
) -> None:
    for url in (
        "https://mahadbt.maharashtra.gov.in/SchemeData/SchemeData?str=E9DDFA703C38E51A",
        "https://www.myscheme.gov.in/schemes/x",
        "https://www.digilocker.gov.in/",
    ):
        policy, why = fetch_policy(url)
        assert policy == "manual" and why and "Never fetched" in why
    assert fetch_policy(f"{TEST_HOST}/a.pdf") == ("automatic", None)


def test_default_config_fetches_nothing() -> None:
    assert fetch_policy(f"{TEST_HOST}/a.pdf")[0] == "manual"


def test_registry_comes_from_the_inventory_and_real_schemes(db: Session) -> None:
    created = sync_sources(db)
    keys = {s.key for s in db.scalars(select(MonitoredSource))}
    assert created == len(keys) > 70
    assert {"listing_mahadbt", "listing_nsp"} <= keys
    assert any(k.startswith("src_") for k in keys)  # GR PDFs of verified schemes
    assert sync_sources(db) == 0  # idempotent


def test_scan_in_mock_mode_touches_no_network_and_asks_for_manual_checks(db: Session) -> None:
    def no_network(url: str) -> bytes:
        raise AssertionError(f"network used: {url}")

    scan = run_scan(db, fetch=no_network, trigger="test")
    assert scan.checked == 0 and scan.errors == 0
    assert scan.manual_due == len(db.scalars(select(MonitoredSource)).all())
    again = run_scan(db, fetch=no_network, trigger="test")
    assert again.manual_due == 0  # an open "check due" event is not repeated


# ------------------------------------------------------------------ detection


def test_new_scheme_on_a_list_page_is_detected(db: Session, allow_test_host: None) -> None:
    source = _test_source(db)
    pages = [
        _listing("Post Matric Scholarship Scheme"),
        _listing(
            "Post Matric Scholarship Scheme",
            "Rajarshi Chhatrapati Shahu Maharaj Shikshan Shulkh Yojana",
        ),
    ]

    def fetch(url: str) -> bytes:
        return b"User-agent: *\nAllow: /\n" if url.endswith("robots.txt") else pages[0]

    first = run_scan(db, fetch=fetch, trigger="test")
    assert first.changed == 0 and first.new_items == 0  # first copy is the baseline
    pages.pop(0)
    second = run_scan(db, fetch=fetch, trigger="test")
    assert second.changed == 1 and second.new_items == 1
    event = db.scalar(select(SourceEvent).where(SourceEvent.kind == "new_item"))
    assert event is not None and "Shahu Maharaj" in event.title
    assert event.resolved_at is None  # waits for an admin
    assert source.last_items and len(source.last_items) == 2


def test_unchanged_content_raises_nothing(db: Session, allow_test_host: None) -> None:
    _test_source(db, kind="scheme_page")

    def fetch(url: str) -> bytes:
        return b"User-agent: *\nAllow: /\n" if url.endswith("robots.txt") else b"Same text"

    run_scan(db, fetch=fetch, trigger="test")
    scan = run_scan(db, fetch=fetch, trigger="test")
    assert scan.checked == 1 and scan.changed == 0


def test_changed_scheme_page_goes_to_review_never_to_students(
    db: Session, allow_test_host: None
) -> None:
    from app.schemes.catalog import REAL_DIR, load_scheme_files
    from app.schemes.real_catalogue import load_real_schemes

    real = load_scheme_files(REAL_DIR)[0]
    load_real_schemes(db, [real])
    _test_source(db, kind="scheme_page", scheme_id=real.scheme_id)
    texts = [b"Income limit Rs. 2,50,000", b"Income limit Rs. 3,00,000"]

    def fetch(url: str) -> bytes:
        return b"User-agent: *\nAllow: /\n" if url.endswith("robots.txt") else texts[0]

    run_scan(db, fetch=fetch, trigger="test")
    texts.pop(0)
    scan = run_scan(db, fetch=fetch, trigger="test")
    assert scan.changed == 1
    event = db.scalar(select(SourceEvent).where(SourceEvent.kind == "changed"))
    assert event is not None and event.ingestion_job_id is not None
    job = db.get(IngestionJob, event.ingestion_job_id)
    assert job is not None and job.status == "queued"
    # The live verified rules are untouched until a reviewer approves the new extraction.
    live = [s for s in published_schemes(db) if s.scheme_id == real.scheme_id]
    assert live and live[0].criteria == real.criteria and live[0].version == 1
    assert [e.id for e in source_alerts(db, real.scheme_id)] == [event.id]


def test_fetch_errors_are_recorded_once(db: Session, allow_test_host: None) -> None:
    source = _test_source(db, kind="scheme_page")

    def broken(url: str) -> bytes:
        raise OSError("connection refused")

    run_scan(db, fetch=broken, trigger="test")
    scan = run_scan(db, fetch=broken, trigger="test")
    assert scan.errors == 1 and source.consecutive_failures == 2
    errors = db.scalars(select(SourceEvent).where(SourceEvent.kind == "error")).all()
    assert len(errors) == 1


def test_manual_upload_resolves_the_due_check_and_detects_changes(db: Session) -> None:
    sync_sources(db)
    run_scan(db, fetch=lambda url: b"", trigger="test")
    source = db.scalar(select(MonitoredSource).where(MonitoredSource.key == "listing_mahadbt"))
    assert source is not None
    scan, events = upload_copy(db, source, _listing("Post Matric Scholarship"), "list.html", None)
    assert [e.kind for e in events] == ["first_snapshot"]
    due = db.scalar(
        select(SourceEvent).where(
            SourceEvent.source_id == source.id, SourceEvent.kind == "manual_check_due"
        )
    )
    assert due is not None and due.resolution == "copy uploaded"
    _, events = upload_copy(
        db, source, _listing("Post Matric Scholarship", "New Fellowship Yojana"), "l.html", None
    )
    assert [e.kind for e in events] == ["new_item"]


def test_extract_items_keeps_scheme_titles_only() -> None:
    page = _listing("Post Matric Scholarship", "Contact us", "Login", "Hostel Allowance Scheme")
    assert extract_items(page) == ["Hostel Allowance Scheme", "Post Matric Scholarship"]
    assert extract_items(b"%PDF-1.4 binary") == []


def test_first_copy_is_informational(db: Session) -> None:
    from app.ingestion.connectors import from_upload
    from app.models import ScanRun
    from app.models.base import utcnow

    source = _test_source(db, kind="scheme_page")
    scan = ScanRun(trigger="test", started_at=utcnow())
    db.add(scan)
    db.flush()
    events = check_content(db, source, from_upload(b"hello world", "a.txt"), scan)
    assert events[0].kind == "first_snapshot" and events[0].resolved_at is not None


# ------------------------------------------------------------------ API


def test_dashboard_and_actions_need_staff(client: TestClient, db: Session) -> None:
    make_user(db, Role.STUDENT, "s@example.test")
    make_user(db, Role.SUPER_ADMIN, "r@example.test")
    student = auth_header(login(client, "s@example.test"))
    reviewer = auth_header(login(client, "r@example.test"))
    assert client.get("/api/admin/monitoring", headers=student).status_code == 403
    assert client.post("/api/admin/monitoring/scan", headers=student).status_code == 403

    board = client.get("/api/admin/monitoring", headers=reviewer)
    assert board.status_code == 200, board.text
    data = board.json()
    assert data["sources_total"] > 70 and data["sources_automatic"] == 0
    assert data["coverage"]["verified"] >= 20

    scan = client.post("/api/admin/monitoring/scan", headers=reviewer).json()
    assert scan["manual_due"] == data["sources_total"]
    events = client.get("/api/admin/monitoring/events", headers=reviewer).json()
    assert len(events) == scan["manual_due"]

    sources = client.get("/api/admin/monitoring/sources", headers=reviewer).json()
    listing = next(s for s in sources if s["key"] == "listing_mahadbt")
    assert listing["policy"] == "manual"
    up = client.post(
        f"/api/admin/monitoring/sources/{listing['id']}/upload",
        headers=reviewer,
        files={"file": ("list.html", _listing("Post Matric Scholarship"), "text/html")},
    )
    assert up.status_code == 200, up.text
    assert [e["kind"] for e in up.json()] == ["first_snapshot"]

    event_id = events[0]["id"]
    done = client.post(
        f"/api/admin/monitoring/events/{event_id}/resolve",
        headers=reviewer,
        json={"resolution": "checked, no change"},
    )
    assert done.status_code in (200, 409)
    coverage = client.get("/api/admin/monitoring/coverage", headers=reviewer).json()
    assert len(coverage["schemes"]) >= 70


def test_students_see_pending_schemes_and_change_alerts(client: TestClient, db: Session) -> None:
    pending = client.get("/api/schemes-pending").json()
    # Every inventory scheme still awaiting its rules is listed (count from the inventory,
    # so encoding more schemes does not break this test).
    inventory = yaml.safe_load(INVENTORY_PATH.read_text(encoding="utf-8"))["schemes"]
    not_encoded = [e for e in inventory if e["status"] in ("awaiting_source", "incomplete")]
    assert len(not_encoded) > 0 and len(pending) == len(not_encoded)
    assert all(p["status"] in ("awaiting_source", "incomplete") and p["url"] for p in pending)
    assert client.get("/api/schemes/mh_obc_post_matric/alerts").json() == []
