"""Digital asset requirements over HTTP (section 1.3, FR-028 .. FR-043).

Each block of tests is labelled with the requirement it checks.
"""

import hashlib
import struct
import zlib

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import Asset, DuplicateAttempt, OwnershipHistory, User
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


# --- FR-029: every uploaded asset requires a title ---


def duplicate_attempt_count(db):
    return db.scalar(select(func.count()).select_from(DuplicateAttempt))


def test_fr029_title_is_saved_with_the_asset(client, db, make_user):
    artist = make_user("fr029_ok")

    res = upload(client, auth(artist), title="Morning Fog", image=png(290))

    assert res.status_code == 201, res.text
    assert res.json()["title"] == "Morning Fog"
    assert db.get(Asset, res.json()["id"]).title == "Morning Fog"


def test_fr029_title_is_trimmed(client, db, make_user):
    artist = make_user("fr029_trim")

    res = upload(client, auth(artist), title="  Morning Fog \n", image=png(291))

    assert res.status_code == 201, res.text
    assert db.get(Asset, res.json()["id"]).title == "Morning Fog"


def test_fr029_missing_title_is_rejected(client, db, make_user):
    artist = make_user("fr029_missing")
    before = asset_count(db)

    res = client.post(
        "/api/assets",
        files={"image": ("art.png", png(292), "image/png")},
        data={"description": "No title here."},
        headers=auth(artist),
    )

    assert res.status_code == 422
    assert res.json()["detail"][0]["loc"] == ["body", "title"]
    assert asset_count(db) == before


def test_fr029_empty_title_is_rejected(client, db, make_user):
    artist = make_user("fr029_empty")
    before = asset_count(db)

    res = upload(client, auth(artist), title="", image=png(293))

    assert res.status_code == 422
    assert asset_count(db) == before


@pytest.mark.parametrize("title", ["   ", "\t\n", "   "])
def test_fr029_blank_title_is_rejected(client, db, make_user, title):
    artist = make_user("fr029_blank")
    before = asset_count(db)

    res = upload(client, auth(artist), title=title, image=png(294))

    assert res.status_code == 400
    assert res.json()["detail"] == "Title is required"
    assert asset_count(db) == before


def test_fr029_title_over_200_characters_is_rejected(client, db, make_user):
    artist = make_user("fr029_long")
    before = asset_count(db)

    res = upload(client, auth(artist), title="x" * 201, image=png(295))

    assert res.status_code == 422
    assert asset_count(db) == before


def test_fr029_title_of_exactly_200_characters_is_accepted(client, make_user):
    artist = make_user("fr029_max")

    res = upload(client, auth(artist), title="x" * 200, image=png(296))

    assert res.status_code == 201, res.text


def test_fr029_missing_title_is_checked_before_the_image(client, db, make_user, tmp_path):
    """The upload is refused before hashing: no file stored, no duplicate attempt logged,
    even when the image itself is an already registered one."""
    artist = make_user("fr029_order")
    assert upload(client, auth(artist), image=png(297)).status_code == 201
    stored = set(tmp_path.iterdir())
    attempts = duplicate_attempt_count(db)

    res = upload(client, auth(artist), title="   ", image=png(297))

    assert res.status_code == 400
    assert set(tmp_path.iterdir()) == stored
    assert duplicate_attempt_count(db) == attempts


# --- FR-030: every uploaded asset requires a description ---


def test_fr030_description_is_saved_with_the_asset(client, db, make_user):
    artist = make_user("fr030_ok")

    res = upload(client, auth(artist), description="Ink on paper, 2026.", image=png(300))

    assert res.status_code == 201, res.text
    assert res.json()["description"] == "Ink on paper, 2026."
    assert db.get(Asset, res.json()["id"]).description == "Ink on paper, 2026."


def test_fr030_description_keeps_inner_lines_but_is_trimmed(client, db, make_user):
    artist = make_user("fr030_lines")

    res = upload(client, auth(artist), description="\n  Line one.\n\nLine two.  \n", image=png(301))

    assert res.status_code == 201, res.text
    assert db.get(Asset, res.json()["id"]).description == "Line one.\n\nLine two."


def test_fr030_missing_description_is_rejected(client, db, make_user):
    artist = make_user("fr030_missing")
    before = asset_count(db)

    res = client.post(
        "/api/assets",
        files={"image": ("art.png", png(302), "image/png")},
        data={"title": "No description"},
        headers=auth(artist),
    )

    assert res.status_code == 422
    assert res.json()["detail"][0]["loc"] == ["body", "description"]
    assert asset_count(db) == before


def test_fr030_empty_description_is_rejected(client, db, make_user):
    artist = make_user("fr030_empty")
    before = asset_count(db)

    res = upload(client, auth(artist), description="", image=png(303))

    assert res.status_code == 422
    assert asset_count(db) == before


@pytest.mark.parametrize("description", ["   ", "\t\n", "\n\n\n"])
def test_fr030_blank_description_is_rejected(client, db, make_user, description):
    artist = make_user("fr030_blank")
    before = asset_count(db)

    res = upload(client, auth(artist), description=description, image=png(304))

    assert res.status_code == 400
    assert res.json()["detail"] == "Description is required"
    assert asset_count(db) == before


def test_fr030_description_over_5000_characters_is_rejected(client, db, make_user):
    artist = make_user("fr030_long")
    before = asset_count(db)

    res = upload(client, auth(artist), description="x" * 5001, image=png(305))

    assert res.status_code == 422
    assert asset_count(db) == before


def test_fr030_description_of_exactly_5000_characters_is_accepted(client, make_user):
    artist = make_user("fr030_max")

    res = upload(client, auth(artist), description="x" * 5000, image=png(306))

    assert res.status_code == 201, res.text


def test_fr030_missing_description_is_checked_before_the_image(client, db, make_user, tmp_path):
    """Like FR-029: refused before hashing, so no file and no duplicate attempt."""
    artist = make_user("fr030_order")
    assert upload(client, auth(artist), image=png(307)).status_code == 201
    stored = set(tmp_path.iterdir())
    attempts = duplicate_attempt_count(db)

    res = upload(client, auth(artist), description="   ", image=png(307))

    assert res.status_code == 400
    assert set(tmp_path.iterdir()) == stored
    assert duplicate_attempt_count(db) == attempts


# --- FR-031: a cryptographic hash (SHA-256) is calculated from each uploaded image ---


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        # Official SHA-256 test vectors (FIPS 180-2).
        (b"", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"),
        (b"abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
    ],
)
def test_fr031_hash_function_is_sha256(data, expected):
    assert asset_service.compute_image_hash(data) == expected


def test_fr031_hash_is_lowercase_hex_of_64_characters():
    digest = asset_service.compute_image_hash(png(310))

    assert len(digest) == 64
    assert all(c in "0123456789abcdef" for c in digest)


def test_fr031_uploaded_asset_hash_is_sha256_of_the_file_bytes(client, db, make_user):
    artist = make_user("fr031_upload")
    image = png(311)

    res = upload(client, auth(artist), image=image)

    assert res.status_code == 201, res.text
    expected = hashlib.sha256(image).hexdigest()
    assert res.json()["sha256"] == expected
    assert db.get(Asset, res.json()["id"]).sha256 == expected


def test_fr031_hash_covers_the_whole_file(client, make_user):
    """A change in the very last byte must change the hash: nothing is truncated."""
    artist = make_user("fr031_whole")
    image = png(312) + b"\x00" * 1000
    changed = image[:-1] + b"\x01"

    first = upload(client, auth(artist), image=image).json()
    second = upload(client, auth(artist), image=changed).json()

    assert first["sha256"] == hashlib.sha256(image).hexdigest()
    assert second["sha256"] == hashlib.sha256(changed).hexdigest()
    assert first["sha256"] != second["sha256"]


def test_fr031_hash_ignores_filename_content_type_and_text(client, make_user):
    """Only the image bytes are hashed, not the metadata sent with them."""
    image = png(313)
    artist = make_user("fr031_meta")

    res = upload(
        client,
        auth(artist),
        image=image,
        filename="renamed.jpg",
        content_type="application/octet-stream",
        title="Any title",
        description="Any description",
    )

    assert res.status_code == 201, res.text
    assert res.json()["sha256"] == hashlib.sha256(image).hexdigest()


def test_fr031_stored_file_is_named_by_its_hash_and_matches_it(client, db, make_user, tmp_path):
    artist = make_user("fr031_store")

    res = upload(client, auth(artist), image=png(314))

    digest = res.json()["sha256"]
    asset = db.get(Asset, res.json()["id"])
    assert asset.storage_key == f"{digest}.png"
    assert hashlib.sha256((tmp_path / asset.storage_key).read_bytes()).hexdigest() == digest
    # The served image hashes to the same fingerprint the asset shows.
    assert hashlib.sha256(client.get(res.json()["image_url"]).content).hexdigest() == digest
