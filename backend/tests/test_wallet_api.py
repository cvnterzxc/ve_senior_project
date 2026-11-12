"""Wallet, transfer and issuance endpoints over HTTP (FR-012 .. FR-027)."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import LedgerTransaction, TransferRequest, User, Wallet
from app.services import auth_service
from app.services.ledger_service import verify_chain
from app.services.wallet_service import get_balance


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.setattr(app, "dependency_overrides", {**app.dependency_overrides, get_db: lambda: db})
    with TestClient(app) as client:
        yield client


@pytest.fixture
def people(db):
    """Alice with 100 tokens, Bob with 0, and an administrator."""

    def make(nickname, role="user"):
        return User(
            email=f"{nickname}@university.edu",
            nickname=nickname,
            password_hash="x",
            role=role,
            status="active",
        )

    alice, bob, admin = make("wapi_alice"), make("wapi_bob"), make("wapi_admin", "admin")
    db.add_all([alice, bob, admin])
    db.flush()
    db.add_all([Wallet(user_id=alice.id, balance=100), Wallet(user_id=bob.id, balance=0)])
    db.commit()
    return alice, bob, admin


def auth(user):
    return {"Authorization": "Bearer " + auth_service.create_access_token(user)}


def ledger_size(db) -> int:
    return db.scalar(select(func.count()).select_from(LedgerTransaction))


def preview(client, sender, recipient, amount):
    return client.post(
        "/api/transfers/preview",
        json={"recipient": recipient.nickname, "amount": amount},
        headers=auth(sender),
    )


def confirm(client, sender, transfer_id):
    return client.post(
        "/api/transfers/confirm", json={"transfer_id": transfer_id}, headers=auth(sender)
    )


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/wallet"),
        ("GET", "/api/wallet/history"),
        ("POST", "/api/transfers/preview"),
        ("POST", "/api/transfers/confirm"),
    ],
)
def test_wallet_routes_require_authentication(client, method, path):
    assert client.request(method, path).status_code == 401


def test_balance_and_empty_history(client, people):
    alice, bob, _ = people
    assert client.get("/api/wallet", headers=auth(alice)).json() == {"balance": 100}  # FR-012
    history = client.get("/api/wallet/history", headers=auth(bob))
    assert history.status_code == 200
    assert history.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}


def test_preview_shows_details_and_moves_nothing(client, db, people):
    alice, bob, _ = people
    before = ledger_size(db)

    response = preview(client, alice, bob, 30)

    assert response.status_code == 200
    body = response.json()
    assert body["recipient"] == {"id": bob.id, "nickname": bob.nickname}
    assert (body["amount"], body["balance"], body["balance_after"]) == (30, 100, 70)
    # FR-019: nothing is committed until the user confirms.
    assert get_balance(db, alice.id) == 100 and get_balance(db, bob.id) == 0
    assert ledger_size(db) == before


def test_confirmed_transfer_moves_tokens_and_is_recorded(client, db, people):
    alice, bob, _ = people
    transfer_id = preview(client, alice, bob, 30).json()["transfer_id"]

    response = confirm(client, alice, transfer_id)

    assert response.status_code == 200
    record = response.json()
    assert record["kind"] == "transfer"
    assert record["source"]["user_id"] == alice.id  # FR-015
    assert record["destination"]["user_id"] == bob.id  # FR-016
    assert record["amount"] == 30  # FR-017
    assert record["completed_at"]  # FR-018
    assert record["initiated_by"] == alice.id
    assert get_balance(db, alice.id) == 70 and get_balance(db, bob.id) == 30  # FR-022, FR-024
    assert verify_chain(db)

    request = db.get(TransferRequest, transfer_id)
    assert request.status == "confirmed" and request.ledger_transaction_id == record["id"]

    # FR-013: both sides see the movement in their history.
    sent = client.get("/api/wallet/history", headers=auth(alice)).json()
    assert sent["total"] == 1
    assert (sent["items"][0]["direction"], sent["items"][0]["delta"]) == ("out", -30)
    assert sent["items"][0]["destination"]["nickname"] == bob.nickname
    received = client.get("/api/wallet/history", headers=auth(bob)).json()["items"][0]
    assert (received["id"], received["direction"], received["delta"]) == (record["id"], "in", 30)


def test_a_transfer_can_be_confirmed_only_once(client, db, people):
    alice, bob, _ = people
    transfer_id = preview(client, alice, bob, 30).json()["transfer_id"]
    assert confirm(client, alice, transfer_id).status_code == 200

    assert confirm(client, alice, transfer_id).status_code == 409

    assert get_balance(db, alice.id) == 70 and get_balance(db, bob.id) == 30


def test_only_the_sender_can_confirm(client, db, people):
    alice, bob, _ = people
    transfer_id = preview(client, alice, bob, 30).json()["transfer_id"]

    assert confirm(client, bob, transfer_id).status_code == 404
    assert confirm(client, alice, 2147483647).status_code == 404

    assert get_balance(db, alice.id) == 100


def test_expired_preview_cannot_be_confirmed(client, db, people, monkeypatch):
    alice, bob, _ = people
    monkeypatch.setattr(settings, "transfer_confirmation_ttl_minutes", -1)
    transfer_id = preview(client, alice, bob, 30).json()["transfer_id"]

    assert confirm(client, alice, transfer_id).status_code == 409

    assert get_balance(db, alice.id) == 100


def test_insufficient_tokens_are_rejected(client, db, people):
    alice, bob, _ = people
    assert preview(client, alice, bob, 101).status_code == 409  # FR-020, at preview

    # Two previews that are each affordable, but not together.
    first = preview(client, alice, bob, 60).json()["transfer_id"]
    second = preview(client, alice, bob, 60).json()["transfer_id"]
    assert confirm(client, alice, first).status_code == 200
    before = ledger_size(db)

    assert confirm(client, alice, second).status_code == 409  # FR-020, under lock

    # FR-021, FR-023: nothing changed, and the request was not marked confirmed.
    assert get_balance(db, alice.id) == 40 and get_balance(db, bob.id) == 60
    assert ledger_size(db) == before
    assert db.get(TransferRequest, second).status == "pending"


def test_invalid_transfer_requests(client, people):
    alice, bob, _ = people
    assert preview(client, alice, alice, 10).status_code == 400  # to yourself
    response = client.post(
        "/api/transfers/preview", json={"recipient": "nobody_here", "amount": 10}, headers=auth(alice)
    )
    assert response.status_code == 404
    for amount in (0, -5, "many"):
        assert preview(client, alice, bob, amount).status_code == 422
    response = client.post(
        "/api/transfers/preview",
        json={"recipient": bob.nickname, "amount": 10, "sender": bob.nickname},
        headers=auth(alice),
    )
    assert response.status_code == 422  # the sender is always the signed-in user


def test_admin_issues_tokens_with_a_traceable_record(client, db, people):
    _, bob, admin = people
    supply_before = db.scalar(select(func.sum(Wallet.balance)).where(Wallet.kind == "user"))

    response = client.post(
        "/api/admin/issue", json={"recipient": bob.nickname, "amount": 50}, headers=auth(admin)
    )

    assert response.status_code == 201  # FR-025
    record = response.json()
    assert record["kind"] == "issuance"
    assert record["source"]["kind"] == "issuance" and record["source"]["user_id"] is None
    assert record["destination"]["user_id"] == bob.id
    assert record["amount"] == 50
    assert record["initiated_by"] == admin.id  # FR-026
    assert get_balance(db, bob.id) == 50
    supply_after = db.scalar(select(func.sum(Wallet.balance)).where(Wallet.kind == "user"))
    assert supply_after == supply_before + 50  # UC-05 postcondition
    assert verify_chain(db)

    item = client.get("/api/wallet/history", headers=auth(bob)).json()["items"][0]
    assert (item["kind"], item["direction"], item["delta"]) == ("issuance", "in", 50)


def test_regular_user_cannot_issue_tokens(client, db, people):
    alice, bob, _ = people
    before = ledger_size(db)

    response = client.post(
        "/api/admin/issue", json={"recipient": bob.nickname, "amount": 50}, headers=auth(alice)
    )

    assert response.status_code == 403  # FR-027
    assert get_balance(db, bob.id) == 0
    assert ledger_size(db) == before


def test_issue_validates_recipient_and_amount(client, people):
    _, bob, admin = people
    response = client.post(
        "/api/admin/issue", json={"recipient": "nobody_here", "amount": 50}, headers=auth(admin)
    )
    assert response.status_code == 404
    response = client.post(
        "/api/admin/issue", json={"recipient": bob.nickname, "amount": 0}, headers=auth(admin)
    )
    assert response.status_code == 422
