"""Institute student invitation lifecycle, CSV validation, bulk batching, and real SMTP delivery."""

import contextlib
import csv
import io
import secrets
import time
from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.institutions.dashboard import shared_user_ids
from app.models import Institution, InstitutionInvite, InstitutionMember, InviteBatch, User
from app.notifications.notifier import (
    Email,
    SmtpConfigError,
    SmtpDeliveryError,
    SmtpNotifier,
    get_notifier,
    is_valid_email,
    safe_email,
    smtp_required,
    validate_smtp_config,
)
from app.notifications.service import render_html_email

INVITE_TTL_DAYS = 7
CODE_TTL_MINUTES = 15
MAX_CSV_ROWS = 5000
MAX_SMTP_ATTEMPTS = 3
VALID_CATEGORIES = {
    "OPEN",
    "OBC",
    "SC",
    "ST",
    "VJNT",
    "SBC",
    "SEBC",
    "EWS",
    "NT",
    "NT-A",
    "NT-B",
    "NT-C",
    "NT-D",
}


class CSVValidationError(Exception):
    """Raised when an uploaded CSV file cannot be parsed or lacks required headers/rows."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def invite_state(invite: InstitutionInvite, now: datetime | None = None) -> str:
    """Compute the current lifecycle status of an invitation."""
    now = now or datetime.now(UTC)
    if invite.used_at is not None:
        return "accepted"
    if invite.revoked_at is not None:
        return "revoked"
    exp = _aware(invite.expires_at)
    if exp is not None and exp <= now:
        return "expired"
    if invite.delivery_status == "failed":
        return "failed"
    return "pending"


class InviteRowInput(BaseModel):
    email: str
    course_stream: str | None = None
    course_year: int | None = None
    category: str | None = None
    district: str | None = None


class InvitePreviewRow(BaseModel):
    row_number: int
    email: str
    course_stream: str | None = None
    course_year: int | None = None
    category: str | None = None
    district: str | None = None
    status: str  # ready | invalid | duplicate | already_member | already_invited
    reason: str | None = None


class InvitePreviewOut(BaseModel):
    total: int
    ready: int
    invalid: int
    duplicate: int
    already_member: int
    already_invited: int
    delivery_mode: str
    smtp_configured: bool
    smtp_error: str | None = None
    rows: list[InvitePreviewRow]


class InviteBatchOut(BaseModel):
    id: int
    status: str  # queued | running | completed | completed_with_errors | failed
    delivery_mode: str
    total: int
    queued: int
    sending: int
    smtp_accepted: int
    failed: int
    retrying: int
    skipped: int
    error: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None


class InviteStatusOut(BaseModel):
    id: int
    email: str
    course_stream: str | None
    course_year: int | None
    category: str | None
    district: str | None
    status: str  # pending | accepted | expired | revoked | failed
    delivery_status: str  # queued | sending | smtp_accepted | failed | simulated | pending | sent
    delivery_error: str | None
    attempts: int = 0
    consent_status: str  # not_joined | pending | granted
    created_at: datetime | None
    sent_at: datetime | None
    expires_at: datetime | None
    used_at: datetime | None
    revoked_at: datetime | None


class InviteSummaryOut(BaseModel):
    total_invited: int
    pending: int
    smtp_accepted: int
    failed: int
    joined: int
    consent_pending: int
    sharing_data: int
    expired: int
    revoked: int
    expired_or_failed: int


class InviteListOut(BaseModel):
    delivery_mode: str
    smtp_configured: bool
    smtp_error: str | None = None
    active_batch: InviteBatchOut | None = None
    summary: InviteSummaryOut
    invitations: list[InviteStatusOut]


def _smtp_status(*, require_smtp: bool = False) -> tuple[bool, str | None]:
    try:
        validate_smtp_config(require_smtp=require_smtp)
        return True, None
    except SmtpConfigError as exc:
        return False, exc.message


def _existing_member_emails(db: Session, institution_id: int) -> set[str]:
    rows = db.scalars(
        select(User.email)
        .join(InstitutionMember, InstitutionMember.user_id == User.id)
        .where(
            InstitutionMember.institution_id == institution_id,
            InstitutionMember.member_role == "student",
        )
    )
    return {e.lower() for e in rows}


def _active_invited_emails(db: Session, institution_id: int, now: datetime) -> set[str]:
    rows = db.scalars(
        select(InstitutionInvite).where(
            InstitutionInvite.institution_id == institution_id,
            InstitutionInvite.used_at.is_(None),
            InstitutionInvite.revoked_at.is_(None),
        )
    )
    active = set()
    for inv in rows:
        exp = _aware(inv.expires_at)
        if exp is None or exp > now:
            active.add(inv.email.lower())
    return active


def preview_invite_csv(db: Session, institution_id: int, csv_text: str) -> InvitePreviewOut:
    """Parse and validate a CSV of students without creating or sending invitations."""
    if "\x00" in csv_text:
        raise CSVValidationError("malformed_csv", "Malformed CSV file (contains binary NUL bytes).")
    cleaned = csv_text.lstrip("\ufeff").strip()
    if not cleaned:
        raise CSVValidationError("empty_csv", "The uploaded CSV file is empty.")

    try:
        reader = csv.DictReader(io.StringIO(cleaned))
        raw_headers = reader.fieldnames
    except csv.Error as exc:
        raise CSVValidationError("malformed_csv", f"Malformed CSV: {exc}") from exc

    if not raw_headers:
        raise CSVValidationError("empty_csv", "The uploaded CSV file has no headers.")

    normalized_headers = [(h or "").strip().lower() for h in raw_headers]
    if "email" not in normalized_headers:
        raise CSVValidationError(
            "missing_email_column",
            "CSV must include an 'email' column "
            "(expected: email, course_stream, course_year, category, district).",
        )
    reader.fieldnames = normalized_headers

    try:
        raw_rows = list(reader)
    except csv.Error as exc:
        raise CSVValidationError("malformed_csv", f"Malformed CSV row: {exc}") from exc

    if not raw_rows:
        raise CSVValidationError(
            "empty_csv",
            "The CSV contains a header row but no student records.",
        )
    if len(raw_rows) > MAX_CSV_ROWS:
        raise CSVValidationError(
            "csv_too_large",
            f"CSV exceeds maximum supported size of {MAX_CSV_ROWS} rows.",
        )

    now = datetime.now(UTC)
    members = _existing_member_emails(db, institution_id)
    active_invites = _active_invited_emails(db, institution_id, now)
    seen: set[str] = set()
    rows: list[InvitePreviewRow] = []
    counts = {"ready": 0, "invalid": 0, "duplicate": 0, "already_member": 0, "already_invited": 0}

    for idx, raw in enumerate(raw_rows, start=1):
        email = (raw.get("email") or "").strip().lower()
        year_raw = (raw.get("course_year") or "").strip()
        course_stream = (raw.get("course_stream") or "").strip() or None
        category = (raw.get("category") or "").strip().upper() or None
        district = (raw.get("district") or "").strip() or None

        course_year: int | None = None
        year_invalid = False
        if year_raw:
            if year_raw.isdigit() and 1 <= int(year_raw) <= 6:
                course_year = int(year_raw)
            else:
                year_invalid = True

        cat_invalid = bool(category and category not in VALID_CATEGORIES)

        if not email:
            status, reason = "invalid", "missing_email"
        elif not is_valid_email(email):
            status, reason = "invalid", "invalid_email"
        elif year_invalid:
            status, reason = "invalid", "invalid_course_year"
        elif cat_invalid:
            status, reason = "invalid", "invalid_category"
        elif email in seen:
            status, reason = "duplicate", "duplicate_in_csv"
        elif email in members:
            status, reason = "already_member", "already_linked"
        elif email in active_invites:
            status, reason = "already_invited", "active_invite_exists"
        else:
            status, reason = "ready", None

        if email:
            seen.add(email)
        counts[status] += 1
        rows.append(
            InvitePreviewRow(
                row_number=idx,
                email=email,
                course_stream=course_stream,
                course_year=course_year,
                category=category,
                district=district,
                status=status,
                reason=reason,
            )
        )

    settings = get_settings()
    smtp_ok, smtp_err = _smtp_status(require_smtp=smtp_required(settings))
    return InvitePreviewOut(
        total=len(rows),
        ready=counts["ready"],
        invalid=counts["invalid"],
        duplicate=counts["duplicate"],
        already_member=counts["already_member"],
        already_invited=counts["already_invited"],
        delivery_mode=get_notifier().name,
        smtp_configured=smtp_ok,
        smtp_error=smtp_err,
        rows=rows,
    )


def build_invite_email(invite: InstitutionInvite, institution_name: str) -> Email:
    """Build a personalized invitation email containing link, academic context, and expiry."""
    settings = get_settings()
    link = f"{settings.frontend_url}/join/{invite.token}"
    subject = f"Invitation to join {institution_name} on ClearElig"
    context_parts = [
        p
        for p in [
            f"Course: {invite.course_stream}" if invite.course_stream else None,
            f"Year: {invite.course_year}" if invite.course_year else None,
            f"Category: {invite.category}" if invite.category else None,
            f"District: {invite.district}" if invite.district else None,
        ]
        if p
    ]
    context_line = f" ({', '.join(context_parts)})" if context_parts else ""
    expires_str = invite.expires_at.strftime("%Y-%m-%d") if invite.expires_at else "7 days"
    body = (
        f"Hello,\n\n"
        f"You ({invite.email}) have been invited by {institution_name}{context_line} to link your "
        "ClearElig scholarship readiness profile.\n\n"
        f"Accept Invitation: {link}\n\n"
        f"This secure single-use invitation link expires on {expires_str}.\n"
        "Instructions:\n"
        "1. Open the Accept Invitation link above.\n"
        "2. Existing ClearElig students: log in with this invited email address to accept.\n"
        "3. New students: verify this email with a 6-digit code and register.\n"
        "4. Explicitly choose whether to grant or decline share_institute consent."
    )
    html_body = render_html_email(
        subject,
        body,
        sections=[
            (
                institution_name,
                [
                    f"Invited student: {invite.email}",
                    f"Academic details{context_line}" if context_line else "Student invitation",
                    f"Accept Invitation link: {link}",
                    f"Expires on: {expires_str} (single-use, tied to {invite.email})",
                ],
            )
        ],
    )
    return safe_email(invite.email, subject, body, html_body)


def deliver_invite_email(
    invite: InstitutionInvite,
    institution_name: str,
    *,
    smtp_conn: object | None = None,
    notifier: object | None = None,
) -> tuple[bool, bool]:
    """Attempt email delivery. Returns (accepted, retryable).

    Never marks as smtp_accepted if delivery failed.
    """
    active_notifier = notifier or get_notifier()
    email_msg = build_invite_email(invite, institution_name)
    invite.attempts = (invite.attempts or 0) + 1
    invite.last_attempt_at = datetime.now(UTC)

    try:
        if smtp_conn is not None and isinstance(active_notifier, SmtpNotifier):
            active_notifier.send_on_connection(smtp_conn, email_msg)  # type: ignore[arg-type]
        else:
            active_notifier.send(email_msg)  # type: ignore[attr-defined]
    except SmtpDeliveryError as exc:
        invite.delivery_status = "failed"
        invite.delivery_error = exc.message[:300]
        return False, exc.retryable
    except Exception as exc:
        invite.delivery_status = "failed"
        invite.delivery_error = str(exc)[:300]
        return False, False

    invite.delivery_status = (
        "smtp_accepted" if getattr(active_notifier, "name", "") == "smtp" else "simulated"
    )
    invite.delivery_error = None
    invite.sent_at = datetime.now(UTC)
    return True, False


def _sync_batch_counts(db: Session, batch: InviteBatch) -> None:
    rows = list(db.scalars(select(InstitutionInvite).where(InstitutionInvite.batch_id == batch.id)))
    batch.queued = sum(1 for r in rows if r.delivery_status == "queued")
    batch.sending = sum(1 for r in rows if r.delivery_status == "sending")
    batch.retrying = sum(1 for r in rows if r.delivery_status == "retrying")
    batch.smtp_accepted = sum(
        1 for r in rows if r.delivery_status in ("smtp_accepted", "simulated", "sent")
    )
    batch.failed = sum(1 for r in rows if r.delivery_status == "failed")


def create_invite_batch(
    db: Session,
    inst: Institution,
    rows: list[InviteRowInput],
    *,
    created_by_user_id: int | None = None,
    require_smtp: bool = True,
) -> tuple[InviteBatch, list[InstitutionInvite], int]:
    """Validate SMTP, create an InviteBatch + queued InstitutionInvites, and return them."""
    validate_smtp_config(require_smtp=require_smtp)
    notifier = get_notifier()
    now = datetime.now(UTC)
    members = _existing_member_emails(db, inst.id)
    active = _active_invited_emails(db, inst.id, now)
    seen: set[str] = set()
    skipped = 0

    batch = InviteBatch(
        institution_id=inst.id,
        created_by_user_id=created_by_user_id,
        status="queued",
        delivery_mode=notifier.name,
        total=0,
        queued=0,
        skipped=0,
    )
    db.add(batch)
    db.flush()

    created: list[InstitutionInvite] = []
    for row in rows:
        email = row.email.strip().lower()
        if not is_valid_email(email) or email in seen or email in members or email in active:
            skipped += 1
            continue
        seen.add(email)
        invite = InstitutionInvite(
            institution_id=inst.id,
            batch_id=batch.id,
            email=email,
            token=secrets.token_urlsafe(32),
            course_stream=row.course_stream.strip() if row.course_stream else None,
            course_year=row.course_year,
            category=row.category.strip().upper() if row.category else None,
            district=row.district.strip() if row.district else None,
            expires_at=now + timedelta(days=INVITE_TTL_DAYS),
            delivery_status="queued",
            attempts=0,
        )
        db.add(invite)
        created.append(invite)

    batch.total = len(created)
    batch.queued = len(created)
    batch.skipped = skipped
    if not created:
        batch.status = "completed"
        batch.finished_at = now
    db.flush()
    return batch, created, skipped


def process_invite_batch(
    db: Session,
    batch_id: int,
    *,
    max_attempts: int = MAX_SMTP_ATTEMPTS,
    throttle_s: float = 0.05,
) -> InviteBatch | None:
    """Process all pending invites in a batch safely with connection reuse and retries."""
    batch = db.get(InviteBatch, batch_id)
    if batch is None:
        return None
    inst = db.get(Institution, batch.institution_id)
    if inst is None:
        batch.status = "failed"
        batch.error = "Institution not found."
        batch.finished_at = datetime.now(UTC)
        db.commit()
        return batch

    pending_invites = list(
        db.scalars(
            select(InstitutionInvite)
            .where(
                InstitutionInvite.batch_id == batch_id,
                InstitutionInvite.delivery_status.in_(("queued", "retrying", "sending", "pending")),
                InstitutionInvite.used_at.is_(None),
                InstitutionInvite.revoked_at.is_(None),
            )
            .order_by(InstitutionInvite.id)
        )
    )
    if not pending_invites:
        _sync_batch_counts(db, batch)
        batch.status = "completed" if batch.failed == 0 else "completed_with_errors"
        batch.finished_at = batch.finished_at or datetime.now(UTC)
        db.commit()
        return batch

    batch.status = "running"
    batch.started_at = batch.started_at or datetime.now(UTC)
    db.commit()

    notifier = get_notifier()
    smtp_notifier = notifier if isinstance(notifier, SmtpNotifier) else None
    smtp_conn: object | None = None

    try:
        if smtp_notifier is not None:
            try:
                smtp_conn = smtp_notifier._connect()  # noqa: SLF001
            except SmtpDeliveryError as exc:
                for inv in pending_invites:
                    inv.delivery_status = "failed"
                    inv.delivery_error = exc.message[:300]
                _sync_batch_counts(db, batch)
                batch.status = "failed"
                batch.error = exc.message[:300]
                batch.finished_at = datetime.now(UTC)
                db.commit()
                return batch

        for idx, inv in enumerate(pending_invites):
            inv.delivery_status = "sending"
            db.flush()

            accepted = False
            for attempt in range(1, max_attempts + 1):
                ok, retryable = deliver_invite_email(
                    inv, inst.name, smtp_conn=smtp_conn, notifier=notifier
                )
                if ok:
                    accepted = True
                    break
                if not retryable or attempt >= max_attempts:
                    break
                inv.delivery_status = "retrying"
                _sync_batch_counts(db, batch)
                db.commit()
                if throttle_s > 0:
                    time.sleep(min(1.0, throttle_s * (2**attempt)))
                if smtp_notifier is not None:
                    with contextlib.suppress(Exception):
                        if smtp_conn is not None:
                            smtp_conn.quit()  # type: ignore[attr-defined]
                    try:
                        smtp_conn = smtp_notifier._connect()  # noqa: SLF001
                    except SmtpDeliveryError as exc:
                        inv.delivery_status = "failed"
                        inv.delivery_error = exc.message[:300]
                        smtp_conn = None
                        break

            if not accepted and inv.delivery_status != "failed":
                inv.delivery_status = "failed"

            if (idx + 1) % 5 == 0 or idx == len(pending_invites) - 1:
                _sync_batch_counts(db, batch)
                db.commit()
            if throttle_s > 0 and idx < len(pending_invites) - 1:
                time.sleep(throttle_s)
    finally:
        if smtp_conn is not None:
            with contextlib.suppress(Exception):
                smtp_conn.quit()  # type: ignore[attr-defined]

    _sync_batch_counts(db, batch)
    if batch.failed == 0:
        batch.status = "completed"
    elif batch.smtp_accepted > 0:
        batch.status = "completed_with_errors"
    else:
        batch.status = "failed"
    batch.finished_at = datetime.now(UTC)
    db.commit()
    return batch


def create_and_send_invites(
    db: Session,
    inst: Institution,
    rows: list[InviteRowInput],
    *,
    created_by_user_id: int | None = None,
    require_smtp: bool | None = None,
) -> dict[str, object]:
    """Create invitation records and send synchronously (used by legacy endpoint & tests)."""
    settings = get_settings()
    must_smtp = smtp_required(settings) if require_smtp is None else require_smtp
    batch, created, skipped = create_invite_batch(
        db,
        inst,
        rows,
        created_by_user_id=created_by_user_id,
        require_smtp=must_smtp,
    )
    if created:
        process_invite_batch(db, batch.id, throttle_s=0.0 if settings.app_env == "test" else 0.05)
        db.refresh(batch)
    return {
        "batch": batch,
        "delivery_mode": batch.delivery_mode,
        "sent": batch.smtp_accepted,
        "failed": batch.failed,
        "skipped": skipped,
        "created": created,
    }


def batch_to_out(batch: InviteBatch) -> InviteBatchOut:
    return InviteBatchOut(
        id=batch.id,
        status=batch.status,
        delivery_mode=batch.delivery_mode,
        total=batch.total,
        queued=batch.queued,
        sending=batch.sending,
        smtp_accepted=batch.smtp_accepted,
        failed=batch.failed,
        retrying=batch.retrying,
        skipped=batch.skipped,
        error=batch.error,
        started_at=batch.started_at,
        finished_at=batch.finished_at,
    )


def list_invites(db: Session, inst: Institution) -> InviteListOut:
    """Return all invitations for an institution with lifecycle and consent statuses."""
    now = datetime.now(UTC)
    invites = list(
        db.scalars(
            select(InstitutionInvite)
            .where(InstitutionInvite.institution_id == inst.id)
            .order_by(InstitutionInvite.id.desc())
        )
    )
    latest_batch = db.scalar(
        select(InviteBatch)
        .where(InviteBatch.institution_id == inst.id)
        .order_by(InviteBatch.id.desc())
        .limit(1)
    )
    member_rows = list(
        db.execute(
            select(InstitutionMember, User)
            .join(User, User.id == InstitutionMember.user_id)
            .where(
                InstitutionMember.institution_id == inst.id,
                InstitutionMember.member_role == "student",
            )
        ).all()
    )
    user_by_email = {u.email.lower(): u.id for _, u in member_rows}
    shared = shared_user_ids(db, [u.id for _, u in member_rows])

    out: list[InviteStatusOut] = []
    pending = smtp_accepted = failed = expired = revoked = 0
    for inv in invites:
        st = invite_state(inv, now)
        if st == "pending":
            pending += 1
        elif st == "expired":
            expired += 1
        elif st == "revoked":
            revoked += 1
        elif st == "failed":
            failed += 1

        if inv.delivery_status in ("smtp_accepted", "sent", "simulated"):
            smtp_accepted += 1

        uid = inv.accepted_by_user_id or user_by_email.get(inv.email.lower())
        if uid is not None and st == "accepted":
            consent_st = "granted" if uid in shared else "pending"
        else:
            consent_st = "not_joined"
        out.append(
            InviteStatusOut(
                id=inv.id,
                email=inv.email,
                course_stream=inv.course_stream,
                course_year=inv.course_year,
                category=inv.category,
                district=inv.district,
                status=st,
                delivery_status=inv.delivery_status,
                delivery_error=inv.delivery_error,
                attempts=inv.attempts or 0,
                consent_status=consent_st,
                created_at=inv.created_at,
                sent_at=inv.sent_at,
                expires_at=inv.expires_at,
                used_at=inv.used_at,
                revoked_at=inv.revoked_at,
            )
        )

    joined_count = len(member_rows)
    sharing_count = len(shared)
    settings = get_settings()
    smtp_ok, smtp_err = _smtp_status(require_smtp=smtp_required(settings))
    summary = InviteSummaryOut(
        total_invited=len(invites),
        pending=pending,
        smtp_accepted=smtp_accepted,
        failed=failed,
        joined=joined_count,
        consent_pending=max(0, joined_count - sharing_count),
        sharing_data=sharing_count,
        expired=expired,
        revoked=revoked,
        expired_or_failed=expired + failed + revoked,
    )
    return InviteListOut(
        delivery_mode=get_notifier().name,
        smtp_configured=smtp_ok,
        smtp_error=smtp_err,
        active_batch=batch_to_out(latest_batch) if latest_batch else None,
        summary=summary,
        invitations=out,
    )


def resend_invite(
    inst: Institution,
    invite: InstitutionInvite,
    *,
    require_smtp: bool | None = None,
) -> bool:
    """Rotate token, refresh expiry, and resend the invitation email."""
    settings = get_settings()
    must_smtp = smtp_required(settings) if require_smtp is None else require_smtp
    validate_smtp_config(require_smtp=must_smtp)
    invite.token = secrets.token_urlsafe(32)
    invite.expires_at = datetime.now(UTC) + timedelta(days=INVITE_TTL_DAYS)
    ok, _ = deliver_invite_email(invite, inst.name)
    return ok


def queue_retry_failed_invites(
    db: Session,
    inst: Institution,
    *,
    created_by_user_id: int | None = None,
    require_smtp: bool | None = None,
) -> InviteBatch:
    """Re-queue failed (non-used, non-revoked) invitations without duplicating invite rows."""
    settings = get_settings()
    must_smtp = smtp_required(settings) if require_smtp is None else require_smtp
    validate_smtp_config(require_smtp=must_smtp)
    notifier = get_notifier()
    now = datetime.now(UTC)
    failed_rows = list(
        db.scalars(
            select(InstitutionInvite).where(
                InstitutionInvite.institution_id == inst.id,
                InstitutionInvite.used_at.is_(None),
                InstitutionInvite.revoked_at.is_(None),
                InstitutionInvite.delivery_status == "failed",
            )
        )
    )
    batch = InviteBatch(
        institution_id=inst.id,
        created_by_user_id=created_by_user_id,
        status="queued" if failed_rows else "completed",
        delivery_mode=notifier.name,
        total=len(failed_rows),
        queued=len(failed_rows),
        finished_at=now if not failed_rows else None,
    )
    db.add(batch)
    db.flush()
    for inv in failed_rows:
        inv.batch_id = batch.id
        inv.token = secrets.token_urlsafe(32)
        inv.expires_at = now + timedelta(days=INVITE_TTL_DAYS)
        inv.delivery_status = "queued"
        inv.delivery_error = None
    db.flush()
    return batch


def send_verification_code(invite: InstitutionInvite, institution_name: str) -> str:
    """Send a 6-digit email ownership verification code to the invited address."""
    settings = get_settings()
    validate_smtp_config(require_smtp=smtp_required(settings))
    code = f"{secrets.randbelow(1_000_000):06d}"
    invite.verification_code_hash = hash_password(code)
    invite.verification_expires_at = datetime.now(UTC) + timedelta(minutes=CODE_TTL_MINUTES)
    subject = f"Verify your email for {institution_name} invitation"
    body = (
        f"Your ClearElig email verification code is: {code}\n\n"
        f"Enter this code on the invitation page to verify ownership of {invite.email} "
        f"and complete registration for {institution_name}. Expires in {CODE_TTL_MINUTES} minutes."
    )
    html_body = render_html_email(
        subject,
        body,
        sections=[
            (
                "Email verification code",
                [f"Code: {code}", f"Valid for {CODE_TTL_MINUTES} minutes for {invite.email}"],
            )
        ],
    )
    get_notifier().send(safe_email(invite.email, subject, body, html_body))
    return code
