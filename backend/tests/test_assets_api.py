"""Digital asset requirements over HTTP (section 1.3, FR-028 .. FR-043).

Each block of tests is labelled with the requirement it checks.
"""

import struct
import zlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import Asset, OwnershipHistory, User
from app.services import asset_service, auth_service


def png(seed: int) -> bytes:
    """A tiny valid 1x1 PNG whose pixel (and so hash) depends on `seed`."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    raw = b"\x00" + bytes([seed % 256, (seed // 256) % 256, 11])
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
def make_user(db):
    def make(nickname, status="active"):
        user = User(email=f"{nickname}@university.edu", nickname=nickname, password_hash="x", status=status)
        db.add(user)
        db.commit()
        return user

    return make


def auth(user):
    return {"Authorization": "Bearer " + auth_service.create_access_token(user)}


def upload(client, headers, image=None, filename="art.png", content_type="image/png", **fields):
    data = {"title": "Pink Hour", "description": "Sunset, probably.", **fields}
    files = {} if image is False else {"image": (filename, png(1) if image is None else image, content_type)}
    return client.post("/api/assets", files=files, data=data, headers=headers)


def asset_count(db):
    return db.scalar(select(func.count()).select_from(Asset))


# --- FR-028: an authenticated user can upload an image for asset registration ---


def test_fr028_authenticated_user_can_upload_image(client, db, make_user):
    artist = make_user("fr028_artist")
    before = asset_count(db)

    res = upload(client, auth(artist))

    assert res.status_code == 201, res.text
    body = res.json()
    assert body["title"] == "Pink Hour"
    assert body["image_url"] == f"/api/assets/{body['id']}/image"
    assert asset_count(db) == before + 1
    # The uploaded bytes are stored and served back unchanged.
    assert client.get(body["image_url"]).content == png(1)


@pytest.mark.parametrize(
    ("image", "ext"),
    [
        (b"\xff\xd8\xff\xe0" + b"jpeg-body", "jpg"),
        (b"GIF89a" + b"gif-body", "gif"),
        (b"RIFF\x10\x00\x00\x00WEBP" + b"webp-body", "webp"),
    ],
)
def test_fr028_supported_formats_are_accepted(client, db, make_user, image, ext):
    artist = make_user("fr028_formats")

    res = upload(client, auth(artist), image=image, filename=f"art.{ext}", content_type="image/" + ext)

    assert res.status_code == 201, res.text
    stored = db.get(Asset, res.json()["id"])
    assert stored.storage_key.endswith("." + ext)


def test_fr028_upload_without_token_is_rejected(client, db):
    before = asset_count(db)

    res = upload(client, headers={})

    assert res.status_code == 401
    assert asset_count(db) == before


def test_fr028_upload_with_invalid_token_is_rejected(client, db):
    before = asset_count(db)

    res = upload(client, headers={"Authorization": "Bearer not-a-real-token"})

    assert res.status_code == 401
    assert asset_count(db) == before


def test_fr028_unverified_user_cannot_upload(client, db, make_user):
    """A registered user who has not confirmed their email is not yet authenticated."""
    user = make_user("fr028_pending", status="pending")
    before = asset_count(db)

    res = upload(client, auth(user))

    assert res.status_code == 401
    assert asset_count(db) == before


def test_fr028_image_file_is_required(client, db, make_user):
    artist = make_user("fr028_noimage")
    before = asset_count(db)

    res = upload(client, auth(artist), image=False)

    assert res.status_code == 422
    assert asset_count(db) == before


@pytest.mark.parametrize(
    ("image", "content_type"),
    [
        (b"", "image/png"),  # empty file
        (b"just some text", "image/png"),  # claims to be PNG, is not
        (b"%PDF-1.7 not an image", "application/pdf"),
        (b"<svg xmlns='http://www.w3.org/2000/svg'/>", "image/svg+xml"),  # SVG can carry scripts
    ],
)
def test_fr028_non_image_files_are_rejected(client, db, make_user, image, content_type):
    artist = make_user("fr028_notimage")
    before = asset_count(db)

    res = upload(client, auth(artist), image=image, content_type=content_type)

    assert res.status_code == 400
    assert asset_count(db) == before


def test_fr028_image_over_size_limit_is_rejected(client, db, make_user, monkeypatch):
    artist = make_user("fr028_big")
    monkeypatch.setattr(asset_service, "MAX_IMAGE_BYTES", 64)
    before = asset_count(db)

    res = upload(client, auth(artist), image=png(2) + b"\x00" * 64)

    assert res.status_code == 400
    assert "10 MB" in res.json()["detail"]
    assert asset_count(db) == before


def test_fr028_rejected_upload_leaves_no_partial_records(client, db, make_user, tmp_path):
    artist = make_user("fr028_clean")
    history_before = db.scalar(select(func.count()).select_from(OwnershipHistory))

    upload(client, auth(artist), image=b"not an image")

    assert db.scalar(select(func.count()).select_from(OwnershipHistory)) == history_before
    assert list(tmp_path.iterdir()) == []  # nothing written to storage
