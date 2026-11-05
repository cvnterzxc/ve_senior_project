"""AuthService: registration, email verification, MFA login, roles (UC-01, UC-02)."""

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.user import User, VerificationCode
from app.models.wallet import Wallet
from app.services import email_service, wallet_service

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
NICKNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,50}$")


class RegistrationError(ValueError):
    """Invalid, duplicate or unauthorised registration details (UC-01 error400/409)."""


class InvalidCode(ValueError):
    """Verification code is wrong, expired or already used."""


class InvalidCredentials(ValueError):
    """Wrong email or password, or the account is not active (FR-007)."""


class InvalidToken(ValueError):
    """Access token is malformed, forged or expired."""


def is_allowed_email(email: str) -> bool:
    """Only institutional addresses may register (FR-001, FR-003)."""
    return email.lower().endswith("@" + settings.allowed_email_domain)


def hash_password(password: str) -> str:
    """bcrypt: salted and deliberately slow, so a leaked table is hard to crack."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _hash_code(code: str) -> str:
    # A 6-digit code lives 15 minutes, so a fast hash is enough here.
    return hashlib.sha256(code.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _issue_code(db: Session, user: User, purpose: str) -> str:
    """Store a fresh one-time code (hashed) and return it in plain text for the email.

    Does not commit: the caller commits, then sends the email.
    """
    # A newly requested code replaces previous codes for the same purpose.
    db.execute(
        update(VerificationCode)
        .where(
            VerificationCode.user_id == user.id,
            VerificationCode.purpose == purpose,
            VerificationCode.used_at.is_(None),
        )
        .values(used_at=_now())
    )
    code = f"{secrets.randbelow(10**6):06d}"
    db.add(
        VerificationCode(
            user_id=user.id,
            purpose=purpose,
            code_hash=_hash_code(code),
            expires_at=_now() + timedelta(minutes=settings.verification_code_ttl_minutes),
        )
    )
    return code


def _consume_code(db: Session, user: User, purpose: str, code: str) -> None:
    """Mark a matching unused, unexpired code as used, or raise InvalidCode."""
    candidates = db.scalars(
        select(VerificationCode)
        .where(
            VerificationCode.user_id == user.id,
            VerificationCode.purpose == purpose,
            VerificationCode.used_at.is_(None),
            VerificationCode.expires_at > _now(),
        )
        .with_for_update()  # the same code cannot be used by two requests at once
        .execution_options(populate_existing=True)
    ).all()
    match = next(
        (c for c in candidates if hmac.compare_digest(c.code_hash, _hash_code(code))), None
    )
    if match is None:
        raise InvalidCode("wrong or expired code")
    match.used_at = _now()


def register(db: Session, email: str, nickname: str, password: str) -> User:
    """UC-01 part 1: create a pending user and email them a verification code."""
    email = email.strip().lower()

    # validateEmailFormat() and the other input checks
    if not EMAIL_RE.match(email) or not is_allowed_email(email):
        raise RegistrationError(f"use your @{settings.allowed_email_domain} address")
    if not NICKNAME_RE.match(nickname):
        raise RegistrationError("nickname: 3-50 letters, digits or _")
    if not 8 <= len(password.encode()) <= 72:  # bcrypt ignores bytes past 72
        raise RegistrationError("password: 8-72 UTF-8 bytes")

    try:
        # findUserByEmail()
        user = db.scalar(select(User).where(User.email == email))
        if user is not None and user.status == "active":
            raise RegistrationError("email already registered")

        taken = db.scalar(select(User.id).where(User.nickname == nickname))
        if taken is not None and (user is None or taken != user.id):
            raise RegistrationError("nickname already taken")

        # createPendingUser(). A pending user may register again (e.g. the email
        # never arrived): they still have to prove they own the address.
        if user is None:
            user = User(email=email, status="pending")
            db.add(user)
        user.nickname = nickname
        user.password_hash = hash_password(password)
        db.flush()

        code = _issue_code(db, user, "verify_email")
        db.commit()
    except IntegrityError:
        # Two registrations with the same email/nickname at the same moment:
        # the UNIQUE constraint lets only one through.
        db.rollback()
        raise RegistrationError("email or nickname already registered") from None
    except Exception:
        db.rollback()
        raise

    # sendVerificationEmail(): after commit, so we never email a code that was rolled back.
    email_service.send_verification_email(email, code)
    return user


def verify_email(db: Session, email: str, code: str) -> User:
    """UC-01 part 2: check the code, activate the user, create the wallet and
    add the starting balance, all in one transaction, exactly once (FR-010, FR-011)."""
    email = email.strip().lower()
    try:
        # Lock the user: a double-clicked "verify" waits here, then sees "active".
        user = db.scalar(
            select(User)
            .where(User.email == email)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if user is None or user.status != "pending":
            raise InvalidCode("wrong or expired code")

        # findCode()
        _consume_code(db, user, "verify_email", code)

        # activateUser() (FR-004: the role is Regular User)
        user.status = "active"
        user.role = "user"

        # createWallet() -> recordIssuance(userId, startingBalance)
        db.add(Wallet(user_id=user.id, kind="user", balance=0))
        db.flush()
        wallet_service.mint(db, user.id, settings.starting_balance)

        db.commit()
        return user
    except Exception:
        db.rollback()
        raise


# A real bcrypt hash to check against when the email is unknown, so "no such
# user" takes as long as "wrong password" and timing does not reveal accounts.
_DUMMY_HASH = hash_password("timing-equaliser").encode()


def login(db: Session, email: str, password: str) -> None:
    """UC-02 factor 1: check the password, then email a one-time login code (FR-005, FR-006).

    Every failure raises the same error, so an attacker cannot tell which part was wrong.
    """
    email = email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    stored = user.password_hash.encode() if user else _DUMMY_HASH
    password_bytes = password.encode()
    if len(password_bytes) > 72:
        raise InvalidCredentials("invalid email or password")
    password_ok = bcrypt.checkpw(password_bytes, stored)
    if user is None or not password_ok or user.status != "active":
        raise InvalidCredentials("invalid email or password")  # FR-007

    try:
        code = _issue_code(db, user, "login_mfa")
        db.commit()
    except Exception:
        db.rollback()
        raise
    email_service.send_verification_email(email, code)


def verify_login(db: Session, email: str, code: str) -> str:
    """UC-02 factor 2: check the emailed code and return an access token (JWT)."""
    email = email.strip().lower()
    try:
        user = db.scalar(select(User).where(User.email == email))
        if user is None or user.status != "active":
            raise InvalidCode("wrong or expired code")
        _consume_code(db, user, "login_mfa", code)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return create_access_token(user)


def create_access_token(user: User) -> str:
    """Signed token the frontend sends as `Authorization: Bearer <token>`.

    Signed with jwt_secret (HS256): anyone can read it, nobody can change it
    without the signature breaking.
    """
    now = _now()
    payload = {
        "sub": str(user.id),
        "role": user.role,
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_ttl_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def decode_access_token(token: str) -> int:
    """Return the user id from a valid token, or raise InvalidToken."""
    try:
        # algorithms is pinned: never let the token choose its own algorithm.
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        return int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError, TypeError):
        raise InvalidToken("invalid or expired token") from None
