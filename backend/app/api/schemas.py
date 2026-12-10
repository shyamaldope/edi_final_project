"""Request/response models for the auth and admin API."""

from typing import Annotated, Literal

from email_validator import EmailNotValidError, validate_email
from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.models import Role

Language = Literal["en", "mr", "hi"]


def _check_email(value: str) -> str:
    """Validate syntax and lower-case the address.

    `test_environment=True` allows the reserved `.test` domain, which all our
    synthetic demo accounts use (it can never be a real person's address), and
    skips DNS lookups so validation works offline.
    """
    try:
        return validate_email(
            value, check_deliverability=False, test_environment=True
        ).normalized.lower()
    except EmailNotValidError as exc:
        raise ValueError(str(exc)) from exc


def _check_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Name cannot be blank")
    return cleaned


EmailStr = Annotated[str, Field(max_length=255), AfterValidator(_check_email)]
NameStr = Annotated[str, Field(min_length=1, max_length=200), AfterValidator(_check_name)]


def _check_phone(value: str) -> str:
    cleaned = value.strip()
    digits = [c for c in cleaned if c.isdigit()]
    if len(digits) < 7 or len(digits) > 15 or len(cleaned) > 30:
        raise ValueError("Invalid phone number")
    return cleaned


PhoneStr = Annotated[str, Field(min_length=7, max_length=30), AfterValidator(_check_phone)]


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: NameStr
    preferred_language: Language = "en"
    account_type: Literal["student", "citizen"] = "student"


class RegisterInstituteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: NameStr
    preferred_language: Language = "en"
    institute_name: NameStr
    institute_code: str = Field(pattern=r"^[A-Z0-9_-]{2,40}$")
    district: str = Field(min_length=2, max_length=80)
    address: NameStr
    contact_phone: PhoneStr
    registration_number: str | None = Field(default=None, max_length=100)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


def _not_retired_role(role: Role) -> Role:
    """The separate scheme-reviewer login is retired: review happens in the Admin workspace."""
    if role == Role.REVIEWER:
        raise ValueError("role_retired")
    return role


class CreateUserRequest(RegisterRequest):
    role: Annotated[Role, AfterValidator(_not_retired_role)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role
    preferred_language: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int  # seconds
    user: UserOut
