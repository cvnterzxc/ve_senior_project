"""AuthService: registration, email verification, MFA login, roles (UC-01, UC-02)."""

from app.core.config import settings


def is_allowed_email(email: str) -> bool:
    """Only institutional addresses may register (FR-001, FR-003)."""
    return email.lower().endswith("@" + settings.allowed_email_domain)


def register(db, email: str, nickname: str, password: str):
    """TODO: validate email, reject duplicates, store pending user + hashed code, send email."""
    raise NotImplementedError


def verify_email(db, email: str, code: str):
    """TODO: check code, activate user, create wallet + starting balance exactly once (FR-010, FR-011)."""
    raise NotImplementedError
