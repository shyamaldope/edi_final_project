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


EmailStr = Annotated[str, Field(max_length=255), AfterValidator(_check_email)]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=200)
    preferred_language: Language = "en"


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class CreateUserRequest(RegisterRequest):
    role: Role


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
