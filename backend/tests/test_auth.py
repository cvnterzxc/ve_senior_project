from datetime import timedelta

import bcrypt
import pytest
from sqlalchemy import func, select, update

from app.core.config import settings
from app.models import LedgerTransaction, User, VerificationCode
from app.services import auth_service, email_service
from app.services.auth_service import (
    InvalidCode,
    InvalidCredentials,
    InvalidToken,
    RegistrationError,
    create_access_token,
    decode_access_token,
    login,
    register,
    verify_email,
    verify_login,
)
from app.services.ledger_service import verify_chain
from app.services.wallet_service import get_balance

EMAIL = "student@university.edu"
PASSWORD = "correct horse"


@pytest.fixture
def inbox(monkeypatch):
    """Captures 'sent' emails instead of logging them: {email: last code}."""
    sent = {}
    monkeypatch.setattr(email_service, "send_verification_email", lambda e, c: sent.__setitem__(e, c))
    return sent


def test_register_creates_pending_user_and_sends_code(db, inbox):
    user = register(db, EMAIL, "student", PASSWORD)

    assert user.status == "pending"
    assert len(inbox[EMAIL]) == 6 and inbox[EMAIL].isdigit()
    # Neither the password nor the code is stored in plain text.
    assert user.password_hash != PASSWORD
    assert bcrypt.checkpw(PASSWORD.encode(), user.password_hash.encode())
    stored = db.scalar(select(VerificationCode.code_hash).where(VerificationCode.user_id == user.id))
    assert stored != inbox[EMAIL]


def test_email_is_normalised(db, inbox):
    register(db, "  Student@University.EDU ", "student", PASSWORD)
    assert EMAIL in inbox


@pytest.mark.parametrize(
    ("email", "nickname", "password"),
    [
        ("someone@gmail.com", "student", PASSWORD),  # FR-003: not institutional
        ("not-an-email", "student", PASSWORD),
        (EMAIL, "x", PASSWORD),  # nickname too short
        (EMAIL, "bad nick!", PASSWORD),
        (EMAIL, "student", "short"),
        (EMAIL, "student", "x" * 73),  # bcrypt limit
    ],
)
def test_register_rejects_invalid_input(db, inbox, email, nickname, password):
    with pytest.raises(RegistrationError):
        register(db, email, nickname, password)
    assert inbox == {}


def test_full_registration_gives_wallet_with_starting_balance(db, inbox):
    """UC-01 end to end: register -> code by email -> verify -> active with 100 tokens."""
    register(db, EMAIL, "student", PASSWORD)

    user = verify_email(db, EMAIL, inbox[EMAIL])

    assert user.status == "active"
    assert user.role == "user"  # FR-004
    assert get_balance(db, user.id) == settings.starting_balance  # FR-010, FR-011
    assert verify_chain(db)


def test_wrong_code_is_rejected(db, inbox):
    register(db, EMAIL, "student", PASSWORD)
    wrong = "000000" if inbox[EMAIL] != "000000" else "111111"

    with pytest.raises(InvalidCode):
        verify_email(db, EMAIL, wrong)

    assert db.scalar(select(User.status).where(User.email == EMAIL)) == "pending"


def test_expired_code_is_rejected(db, inbox):
    user = register(db, EMAIL, "student", PASSWORD)
    db.execute(
        update(VerificationCode)
        .where(VerificationCode.user_id == user.id)
        .values(expires_at=auth_service._now() - timedelta(seconds=1))
    )

    with pytest.raises(InvalidCode):
        verify_email(db, EMAIL, inbox[EMAIL])


def test_starting_balance_is_given_exactly_once(db, inbox):
    """FR-011: verifying again (double click, replayed request) adds nothing."""
    register(db, EMAIL, "student", PASSWORD)
    code = inbox[EMAIL]
    user = verify_email(db, EMAIL, code)
    issuances = db.scalar(select(func.count()).select_from(LedgerTransaction))

    with pytest.raises(InvalidCode):
        verify_email(db, EMAIL, code)

    assert get_balance(db, user.id) == settings.starting_balance
    assert db.scalar(select(func.count()).select_from(LedgerTransaction)) == issuances


def test_active_email_cannot_register_again(db, inbox):
    register(db, EMAIL, "student", PASSWORD)
    verify_email(db, EMAIL, inbox[EMAIL])

    with pytest.raises(RegistrationError):
        register(db, EMAIL, "other_nick", PASSWORD)


def test_pending_registration_replaces_old_code(db, inbox, monkeypatch):
    """Only the newest registration code can activate the account."""
    codes = iter([123456, 654321])
    monkeypatch.setattr(auth_service.secrets, "randbelow", lambda _: next(codes))
    register(db, EMAIL, "student", PASSWORD)
    first = inbox[EMAIL]
    register(db, EMAIL, "student", PASSWORD)

    assert db.scalar(select(func.count()).select_from(User).where(User.email == EMAIL)) == 1
    with pytest.raises(InvalidCode):
        verify_email(db, EMAIL, first)
    verify_email(db, EMAIL, inbox[EMAIL])


def test_nickname_must_be_unique(db, inbox):
    register(db, EMAIL, "student", PASSWORD)
    with pytest.raises(RegistrationError):
        register(db, "other@university.edu", "student", PASSWORD)


# ---- UC-02: sign in with multi-factor authentication ----


@pytest.fixture
def active_user(db, inbox):
    register(db, EMAIL, "student", PASSWORD)
    user = verify_email(db, EMAIL, inbox.pop(EMAIL))
    return user


def test_full_login_returns_token_for_the_user(db, inbox, active_user):
    login(db, EMAIL, PASSWORD)
    token = verify_login(db, EMAIL, inbox[EMAIL])

    assert decode_access_token(token) == active_user.id


@pytest.mark.parametrize(
    ("email", "password"),
    [
        (EMAIL, "wrong password"),
        ("nobody@university.edu", PASSWORD),
    ],
)
def test_bad_password_or_unknown_email_gives_same_error(db, inbox, active_user, email, password):
    """FR-007, and no hint about which part was wrong."""
    with pytest.raises(InvalidCredentials, match="invalid email or password"):
        login(db, email, password)
    assert inbox == {}  # no code is sent


def test_pending_user_cannot_log_in(db, inbox):
    register(db, EMAIL, "student", PASSWORD)
    inbox.clear()
    with pytest.raises(InvalidCredentials):
        login(db, EMAIL, PASSWORD)


def test_password_alone_is_not_enough(db, inbox, active_user):
    """FR-006: a wrong second factor denies access."""
    login(db, EMAIL, PASSWORD)
    wrong = "000000" if inbox[EMAIL] != "000000" else "111111"
    with pytest.raises(InvalidCode):
        verify_login(db, EMAIL, wrong)


def test_login_code_works_only_once(db, inbox, active_user):
    login(db, EMAIL, PASSWORD)
    code = inbox[EMAIL]
    verify_login(db, EMAIL, code)
    with pytest.raises(InvalidCode):
        verify_login(db, EMAIL, code)


def test_email_verification_code_is_not_a_login_code(db, inbox):
    """Codes are tied to their purpose."""
    register(db, EMAIL, "student", PASSWORD)
    code = inbox[EMAIL]
    verify_email(db, EMAIL, code)
    with pytest.raises(InvalidCode):
        verify_login(db, EMAIL, code)


def test_tampered_token_is_rejected(active_user):
    token = create_access_token(active_user)
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload}.{signature[:-2]}AA"
    with pytest.raises(InvalidToken):
        decode_access_token(forged)


def test_token_signed_with_another_secret_is_rejected(active_user, monkeypatch):
    monkeypatch.setattr(settings, "jwt_secret", "attacker-secret")
    token = create_access_token(active_user)
    monkeypatch.undo()
    with pytest.raises(InvalidToken):
        decode_access_token(token)


def test_expired_token_is_rejected(active_user, monkeypatch):
    monkeypatch.setattr(settings, "access_token_ttl_minutes", -1)
    token = create_access_token(active_user)
    with pytest.raises(InvalidToken):
        decode_access_token(token)


@pytest.mark.parametrize("token", ["", "not-a-jwt", "a.b.c"])
def test_garbage_token_is_rejected(token):
    with pytest.raises(InvalidToken):
        decode_access_token(token)
