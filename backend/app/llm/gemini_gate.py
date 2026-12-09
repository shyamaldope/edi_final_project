"""May this student's data go to Google Gemini? (journey v2, J1; SPEC_VOICE_ASSISTANT 5.7)

One gate, used for BOTH the existing Gemini document reading and (from J2) Gemini text
understanding. Every check must pass; otherwise the caller uses the offline path (local
document reader / deterministic parser). The gate never changes the model or the
extraction logic; it only decides whether Gemini is called at all.

Checks, in order (the first that fails is the reason):
  not_configured     DOC_AI_PROVIDER is not "gemini" or no GEMINI_API_KEY
  tier_off           GEMINI_TIER=off (the default): nobody's data goes to Gemini
  not_demo_account   GEMINI_TIER=free_demo and this is not a synthetic demo account.
                     On Google's free tier submitted content may be used to improve
                     products and read by human reviewers, so real students never use it.
  no_consent         no active "ai_cloud" consent
  consent_outdated   consent given on an older consent text (asked again on the new one)
  age_unknown        no date of birth the student confirmed (typed, or from a confirmed doc)
  under_18           confirmed age below 18 (Gemini API terms; DPDP: under 18 is a child)
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import Consent, Document, ExtractedField, ProfileAnswer, User

# The "ai_cloud" consent text the student must have agreed to. v2 (J1) added what is sent,
# the 18+ condition and the data-use terms; v3 (J2) adds that typed or spoken TEXT is sent
# too (Gemini understanding). An older consent no longer counts.
AI_CLOUD_TEXT_VERSION = "v3"
# Synthetic demo / test accounts (the only ones allowed on the free tier).
DEMO_EMAIL_SUFFIXES = ("@demo.test", "@example.test")
ADULT_AGE = 18


@dataclass(frozen=True)
class GateDecision:
    allowed: bool
    reason: str  # "ok" or the first failed check (see the module docstring)


def gemini_configured() -> bool:
    settings = get_settings()
    return settings.doc_ai_provider == "gemini" and bool(settings.gemini_api_key.get_secret_value())


def ai_cloud_consent_ok(row: Consent | None) -> bool:
    """An active, granted "ai_cloud" consent on the CURRENT consent text."""
    return (
        row is not None
        and bool(row.granted)
        and row.revoked_at is None
        and row.text_version == AI_CLOUD_TEXT_VERSION
    )


def _latest_ai_consent(db: Session, user_id: int) -> Consent | None:
    return db.scalar(
        select(Consent)
        .where(
            Consent.user_id == user_id,
            Consent.purpose == "ai_cloud",
            Consent.revoked_at.is_(None),
        )
        .order_by(Consent.id.desc())
    )


def _as_date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def confirmed_birth_date(db: Session, user_id: int) -> date | None:
    """Date of birth the student confirmed: from a confirmed document first (documents win
    over typed values, as in the rule engine), else the student's own profile answer.
    An unconfirmed (candidate) value never counts."""
    from_doc = db.scalar(
        select(ExtractedField.value)
        .join(Document, ExtractedField.document_id == Document.id)
        .where(
            Document.user_id == user_id,
            Document.confirmed.is_(True),
            ExtractedField.name == "date_of_birth",
        )
        .order_by(Document.id.desc())
    )
    if (found := _as_date(from_doc)) is not None:
        return found
    typed = db.scalar(
        select(ProfileAnswer.value).where(
            ProfileAnswer.user_id == user_id, ProfileAnswer.field == "date_of_birth"
        )
    )
    return _as_date(typed)


def age_on(birth: date, today: date) -> int:
    return today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))


def gemini_gate(db: Session, user_id: int, today: date | None = None) -> GateDecision:
    """Decide whether this student's data may be sent to Gemini. See the module docstring."""
    if not gemini_configured():
        return GateDecision(False, "not_configured")
    tier = get_settings().gemini_tier
    if tier == "off":
        return GateDecision(False, "tier_off")
    if tier == "free_demo":
        user = db.get(User, user_id)
        if user is None or not user.email.lower().endswith(DEMO_EMAIL_SUFFIXES):
            return GateDecision(False, "not_demo_account")
    row = _latest_ai_consent(db, user_id)
    if row is None or not row.granted:
        return GateDecision(False, "no_consent")
    if not ai_cloud_consent_ok(row):
        return GateDecision(False, "consent_outdated")
    birth = confirmed_birth_date(db, user_id)
    if birth is None:
        return GateDecision(False, "age_unknown")
    if age_on(birth, today or date.today()) < ADULT_AGE:
        return GateDecision(False, "under_18")
    return GateDecision(True, "ok")
