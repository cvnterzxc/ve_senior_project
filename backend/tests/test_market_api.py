"""Assets, marketplace and friends over HTTP (UC-06 .. UC-12)."""

import struct
import zlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import Asset, DuplicateAttempt, Listing, User, Wallet
from app.services import auth_service
from app.services.ledger_service import verify_chain


def png(seed: int) -> bytes:
    """A tiny valid 1x1 PNG whose pixel (and so hash) depends on `seed`."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    raw = b"\x00" + bytes([seed % 256, (seed // 256) % 256, 7])
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


@pytest.fixture
def client(db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    monkeypatch.setattr(app, "dependency_overrides", {**app.dependency_overrides, get_db: lambda: db})
    with TestClient(app) as client:
        yield client


@pytest.fixture
def people(db):
    def make(nickname, balance):
        user = User(email=f"{nickname}@university.edu", nickname=nickname, password_hash="x", status="active")
        db.add(user)
        db.flush()
        db.add(Wallet(user_id=user.id, balance=balance))
        return user

    artist, buyer, broke = make("mkt_artist", 0), make("mkt_buyer", 100), make("mkt_broke", 5)
    db.commit()
    return artist, buyer, broke


def auth(user):
    return {"Authorization": "Bearer " + auth_service.create_access_token(user)}


def upload(client, user, seed=1, title="Pink Hour", description="Sunset, probably."):
    return client.post(
        "/api/assets",
        files={"image": ("art.png", png(seed), "image/png")},
        data={"title": title, "description": description},
        headers=auth(user),
    )


def test_upload_registers_unique_asset_with_initial_owner(client, people):
    artist, *_ = people
    res = upload(client, artist)
    assert res.status_code == 201, res.text
    asset = res.json()
    assert asset["owner"]["nickname"] == artist.nickname
    assert asset["creator"]["nickname"] == artist.nickname
    assert len(asset["sha256"]) == 64
    assert [h["event"] for h in asset["history"]] == ["registered"]

    image = client.get(asset["image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"

    mine = client.get("/api/assets/mine", headers=auth(artist)).json()["items"]
    assert [a["id"] for a in mine] == [asset["id"]]


def test_duplicate_upload_is_rejected_and_recorded(client, db, people):
    artist, buyer, _ = people
    first = upload(client, artist).json()
    check = client.get(f"/api/assets/fingerprint/{first['sha256']}", headers=auth(buyer)).json()
    assert check["registered"] and check["match"]["owner"] == artist.nickname

    res = upload(client, buyer, title="Totally mine")
    assert res.status_code == 409
    assert res.json()["detail"]["asset_id"] == first["id"]
    assert db.scalar(select(func.count()).select_from(Asset)) >= 1
    assert db.scalar(
        select(func.count()).select_from(DuplicateAttempt).where(DuplicateAttempt.user_id == buyer.id)
    ) == 1


@pytest.mark.parametrize(
    "files, data",
    [
        ({"image": ("x.png", b"not an image", "image/png")}, {"title": "T", "description": "D"}),
        ({"image": ("x.png", png(9), "image/png")}, {"title": "  ", "description": "D"}),
        ({"image": ("x.png", png(9), "image/png")}, {"title": "T", "description": "  "}),
    ],
)
def test_upload_validation(client, people, files, data):
    artist, *_ = people
    assert client.post("/api/assets", files=files, data=data, headers=auth(artist)).status_code == 400


def test_list_buy_and_provenance(client, db, people):
    artist, buyer, _ = people
    asset = upload(client, artist, seed=2).json()

    # Non-owners can't list (FR-046).
    assert client.post("/api/listings", json={"asset_id": asset["id"], "price": 40}, headers=auth(buyer)).status_code == 403
    listing = client.post("/api/listings", json={"asset_id": asset["id"], "price": 40}, headers=auth(artist))
    assert listing.status_code == 201
    listing_id = listing.json()["id"]
    # One active listing per asset.
    assert client.post("/api/listings", json={"asset_id": asset["id"], "price": 50}, headers=auth(artist)).status_code == 409

    found = client.get("/api/listings", params={"q": "pink"}, headers=auth(buyer)).json()["items"]
    assert listing_id in [item["id"] for item in found]
    assert client.get("/api/listings", params={"q": "zzz-nothing"}, headers=auth(buyer)).json()["items"] == []

    # Wrong confirmed price is refused, nothing changes.
    assert client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 39}, headers=auth(buyer)).status_code == 409

    res = client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 40}, headers=auth(buyer))
    assert res.status_code == 200, res.text
    assert res.json()["balance"] == 60
    assert res.json()["transaction"]["kind"] == "purchase"

    db.expire_all()
    assert db.get(Asset, asset["id"]).owner_id == buyer.id
    assert db.get(Listing, listing_id).status == "sold"
    assert db.scalar(select(Wallet.balance).where(Wallet.user_id == artist.id)) == 40
    assert verify_chain(db)

    detail = client.get(f"/api/assets/{asset['id']}", headers=auth(buyer)).json()
    assert detail["owner"]["nickname"] == buyer.nickname
    assert detail["listing"] is None
    assert [(h["event"], h["owner"]["nickname"], h["price"]) for h in detail["history"]] == [
        ("registered", artist.nickname, None),
        ("purchased", buyer.nickname, 40),
    ]

    # A second purchase of the same listing fails (FR-064).
    assert client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 40}, headers=auth(buyer)).status_code == 409


def test_failed_purchase_changes_nothing(client, db, people):
    artist, _, broke = people
    asset = upload(client, artist, seed=3).json()
    listing_id = client.post("/api/listings", json={"asset_id": asset["id"], "price": 50}, headers=auth(artist)).json()["id"]

    res = client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 50}, headers=auth(broke))
    assert res.status_code == 409
    db.expire_all()
    assert db.get(Asset, asset["id"]).owner_id == artist.id
    assert db.get(Listing, listing_id).status == "active"
    assert db.scalar(select(Wallet.balance).where(Wallet.user_id == broke.id)) == 5

    # Seller can't buy their own listing.
    assert client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 50}, headers=auth(artist)).status_code == 400


def test_only_seller_can_edit_or_delete_listing(client, people):
    artist, buyer, _ = people
    asset = upload(client, artist, seed=4).json()
    listing_id = client.post("/api/listings", json={"asset_id": asset["id"], "price": 10}, headers=auth(artist)).json()["id"]

    assert client.patch(f"/api/listings/{listing_id}", json={"price": 1}, headers=auth(buyer)).status_code == 403
    assert client.delete(f"/api/listings/{listing_id}", headers=auth(buyer)).status_code == 403
    assert client.patch(f"/api/listings/{listing_id}", json={"price": 12}, headers=auth(artist)).json()["price"] == 12
    assert client.delete(f"/api/listings/{listing_id}", headers=auth(artist)).json()["status"] == "cancelled"
    assert client.delete(f"/api/listings/{listing_id}", headers=auth(artist)).status_code == 409


def test_friends_flow_and_friends_filter(client, people):
    artist, buyer, broke = people
    asset = upload(client, artist, seed=5).json()
    client.post("/api/listings", json={"asset_id": asset["id"], "price": 10}, headers=auth(artist))

    assert client.post("/api/friends", json={"nickname": buyer.nickname}, headers=auth(buyer)).status_code == 409
    sent = client.post("/api/friends", json={"nickname": buyer.nickname}, headers=auth(artist))
    assert sent.status_code == 201 and sent.json()["status"] == "pending"

    incoming = client.get("/api/friends", headers=auth(buyer)).json()["incoming"]
    assert [i["user"]["nickname"] for i in incoming] == [artist.nickname]
    # Only the addressee can accept.
    assert client.post(f"/api/friends/{incoming[0]['id']}/accept", headers=auth(broke)).status_code == 404
    assert client.post(f"/api/friends/{incoming[0]['id']}/accept", headers=auth(buyer)).status_code == 200

    friends = client.get("/api/friends", headers=auth(buyer)).json()["friends"]
    assert friends[0]["user"]["owned"] == 1

    picks = client.get("/api/listings", params={"view": "friends"}, headers=auth(buyer)).json()["items"]
    assert [p["asset"]["id"] for p in picks] == [asset["id"]]
    assert client.get("/api/listings", params={"view": "friends"}, headers=auth(broke)).json()["items"] == []

    profile = client.get(f"/api/users/{artist.nickname}", headers=auth(buyer)).json()
    assert profile["is_friend"] and profile["owned"] == 1
