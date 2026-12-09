"""Database models. Phase 0 only adds the tables auth, audit and LLM logging need.

Other tables from SPEC §11 are added in the phase that first uses them.
"""

from app.models.application import ApplicationRecord
from app.models.audit import AuditLog
from app.models.base import Base
from app.models.document import CONSENT_PURPOSES, Consent, Document, ExtractedField
from app.models.ingestion import IngestionJob, Source, SourceChunk
from app.models.institution import (
    NOTIFICATION_KINDS,
    Institution,
    InstitutionInvite,
    InstitutionMember,
    InviteBatch,
    Notification,
    NotificationPref,
    OperatorSession,
    ReadinessSnapshot,
)
from app.models.llm_call import LlmCall
from app.models.monitoring import MonitoredSource, ScanRun, SourceEvent
from app.models.review import ReviewTask
from app.models.scheme import Scheme, SchemeVersion
from app.models.student import ProfileAnswer, RoadmapStep
from app.models.user import RefreshToken, Role, User

__all__ = [
    "ApplicationRecord",
    "MonitoredSource",
    "ScanRun",
    "SourceEvent",
    "CONSENT_PURPOSES",
    "NOTIFICATION_KINDS",
    "Institution",
    "InstitutionInvite",
    "InstitutionMember",
    "InviteBatch",
    "Notification",
    "NotificationPref",
    "OperatorSession",
    "ReadinessSnapshot",
    "AuditLog",
    "Base",
    "Consent",
    "Document",
    "ExtractedField",
    "IngestionJob",
    "LlmCall",
    "ProfileAnswer",
    "RefreshToken",
    "ReviewTask",
    "RoadmapStep",
    "Role",
    "Scheme",
    "SchemeVersion",
    "Source",
    "SourceChunk",
    "User",
]
