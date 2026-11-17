"""Digital asset requirements over HTTP (section 1.3, FR-028 .. FR-043).

Each block of tests is labelled with the requirement it checks.
"""

import hashlib
import struct
import zlib
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.db import get_db
from app.main import app
from app.models import Asset, DuplicateAttempt, LedgerTransaction, OwnershipHistory, User, Wallet
from app.models.asset import OwnershipHistoryIsAppendOnly, PermanentFieldChanged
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


# --- FR-032: a new image hash is compared against all previously registered assets ---


def test_fr032_new_hash_with_no_match_is_registered(client, make_user):
    artist = make_user("fr032_new")
    assert upload(client, auth(artist), image=png(320)).status_code == 201

    res = upload(client, auth(artist), image=png(321))

    assert res.status_code == 201, res.text


def test_fr032_match_is_found_among_other_users_assets(client, make_user):
    """The comparison covers every registered asset, not only the uploader's own."""
    alice, bob = make_user("fr032_alice"), make_user("fr032_bob")
    first = upload(client, auth(alice), image=png(322)).json()

    res = upload(client, auth(bob), image=png(322))

    assert res.status_code == 409
    assert res.json()["detail"]["asset_id"] == first["id"]


def test_fr032_match_points_to_the_right_asset_among_many(client, make_user):
    artist, other = make_user("fr032_many"), make_user("fr032_many_b")
    ids = [upload(client, auth(artist), image=png(seed)).json()["id"] for seed in (323, 324, 325)]

    res = upload(client, auth(other), image=png(324))

    assert res.status_code == 409
    assert res.json()["detail"]["asset_id"] == ids[1]


def test_fr032_match_is_found_after_the_asset_changed_owner(client, db, make_user):
    """The hash belongs to the asset forever: a sold asset still blocks re-registration."""
    artist, buyer, copier = make_user("fr032_art"), make_user("fr032_buy"), make_user("fr032_copy")
    asset_id = upload(client, auth(artist), image=png(326)).json()["id"]
    db.get(Asset, asset_id).owner_id = buyer.id
    db.commit()

    res = upload(client, auth(copier), image=png(326))

    assert res.status_code == 409
    assert res.json()["detail"]["asset_id"] == asset_id


def test_fr032_comparison_uses_the_hash_not_the_filename_or_title(client, make_user):
    artist = make_user("fr032_meta")
    upload(client, auth(artist), image=png(327), filename="same.png", title="Same")

    same_meta_new_bytes = upload(client, auth(artist), image=png(328), filename="same.png", title="Same")
    new_meta_same_bytes = upload(client, auth(artist), image=png(327), filename="other.png", title="Other")

    assert same_meta_new_bytes.status_code == 201
    assert new_meta_same_bytes.status_code == 409


# FR-032 pre-check: GET /api/assets/fingerprint/{sha256} lets the Create page compare
# before uploading. The binding check still runs again on upload.


def test_fr032_precheck_reports_unregistered_hash(client, make_user):
    user = make_user("fr032_pre_free")
    digest = hashlib.sha256(png(329)).hexdigest()

    res = client.get(f"/api/assets/fingerprint/{digest}", headers=auth(user))

    assert res.status_code == 200
    assert res.json() == {"registered": False, "match": None}


def test_fr032_precheck_reports_registered_hash_with_its_asset(client, make_user):
    artist, other = make_user("fr032_pre_art"), make_user("fr032_pre_other")
    asset = upload(client, auth(artist), image=png(330), title="Taken").json()

    res = client.get(f"/api/assets/fingerprint/{asset['sha256']}", headers=auth(other))

    assert res.status_code == 200
    assert res.json() == {
        "registered": True,
        "match": {"asset_id": asset["id"], "title": "Taken", "owner": artist.nickname},
    }


def test_fr032_precheck_accepts_uppercase_hex(client, make_user):
    artist = make_user("fr032_pre_upper")
    asset = upload(client, auth(artist), image=png(331)).json()

    res = client.get(f"/api/assets/fingerprint/{asset['sha256'].upper()}", headers=auth(artist))

    assert res.json()["registered"] is True


@pytest.mark.parametrize("bad", ["abc", "z" * 64, "a" * 63, "a" * 65])
def test_fr032_precheck_rejects_a_value_that_is_not_sha256(client, make_user, bad):
    user = make_user("fr032_pre_bad")

    res = client.get(f"/api/assets/fingerprint/{bad}", headers=auth(user))

    assert res.status_code == 400


def test_fr032_precheck_requires_authentication(client):
    res = client.get("/api/assets/fingerprint/" + "a" * 64)

    assert res.status_code == 401


# --- FR-033: registration is rejected when the image hash is already registered ---


def ownership_count(db):
    return db.scalar(select(func.count()).select_from(OwnershipHistory))


def test_fr033_duplicate_is_rejected_with_409_and_points_to_the_original(client, make_user):
    alice, bob = make_user("fr033_alice"), make_user("fr033_bob")
    original = upload(client, auth(alice), image=png(333)).json()

    res = upload(client, auth(bob), image=png(333))

    assert res.status_code == 409
    assert res.json()["detail"] == {"message": "This image is already registered", "asset_id": original["id"]}


def test_fr033_owner_cannot_register_the_same_image_twice(client, make_user):
    artist = make_user("fr033_twice")
    assert upload(client, auth(artist), image=png(334)).status_code == 201

    res = upload(client, auth(artist), image=png(334), title="Second try")

    assert res.status_code == 409


def test_fr033_rejected_duplicate_creates_no_asset_and_no_ownership(client, db, make_user):
    alice, bob = make_user("fr033_none_a"), make_user("fr033_none_b")
    upload(client, auth(alice), image=png(335))
    assets, history = asset_count(db), ownership_count(db)

    upload(client, auth(bob), image=png(335), title="Mine now?")

    assert asset_count(db) == assets
    assert ownership_count(db) == history
    assert db.scalar(select(func.count()).select_from(Asset).where(Asset.creator_id == bob.id)) == 0


def test_fr033_rejected_duplicate_leaves_the_original_untouched(client, db, make_user, tmp_path):
    alice, bob = make_user("fr033_keep_a"), make_user("fr033_keep_b")
    original = upload(client, auth(alice), image=png(336), title="Original", description="By Alice").json()
    files = {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()}

    upload(client, auth(bob), image=png(336), title="Stolen", description="By Bob")

    asset = db.get(Asset, original["id"])
    db.refresh(asset)
    assert (asset.title, asset.description) == ("Original", "By Alice")
    assert asset.creator_id == alice.id and asset.owner_id == alice.id
    assert {p.name: p.stat().st_mtime_ns for p in tmp_path.iterdir()} == files  # file not rewritten
    history = client.get(f"/api/assets/{original['id']}/history", headers=auth(alice)).json()["items"]
    assert [h["owner"]["nickname"] for h in history] == [alice.nickname]


def test_fr033_duplicate_is_rejected_even_when_both_pass_the_first_check(client, db, make_user, monkeypatch):
    """Race: two uploads of the same image at once both see "no match", then both insert.
    The UNIQUE constraint on assets.sha256 lets only one through; the other gets 409."""
    alice, bob = make_user("fr033_race_a"), make_user("fr033_race_b")
    image = png(337)
    digest = hashlib.sha256(image).hexdigest()
    real_store = asset_service._store_file
    winner = {}

    def store_then_lose_the_race(storage_key, data):
        real_store(storage_key, data)
        # Alice's request commits first, after Bob's request already checked the hash.
        asset = Asset(
            sha256=digest, title="Alice", description="first", storage_key=storage_key,
            creator_id=alice.id, owner_id=alice.id,
        )
        db.add(asset)
        db.commit()
        winner["id"] = asset.id

    monkeypatch.setattr(asset_service, "_store_file", store_then_lose_the_race)
    attempts = duplicate_attempt_count(db)

    res = upload(client, auth(bob), image=image)

    assert res.status_code == 409
    assert res.json()["detail"]["asset_id"] == winner["id"]
    assert db.scalar(select(func.count()).select_from(Asset).where(Asset.sha256 == digest)) == 1
    assert db.get(Asset, winner["id"]).creator_id == alice.id
    assert duplicate_attempt_count(db) == attempts + 1


# --- FR-034: a rejected duplicate-hash attempt is recorded ---


def attempts_by(db, user):
    return db.scalars(
        select(DuplicateAttempt).where(DuplicateAttempt.user_id == user.id).order_by(DuplicateAttempt.id)
    ).all()


def test_fr034_duplicate_attempt_is_recorded_with_user_hash_and_time(client, db, make_user):
    alice, bob = make_user("fr034_alice"), make_user("fr034_bob")
    original = upload(client, auth(alice), image=png(340)).json()

    res = upload(client, auth(bob), image=png(340))

    assert res.status_code == 409
    [attempt] = attempts_by(db, bob)
    assert attempt.sha256 == original["sha256"]  # links the attempt to the asset it copied
    assert attempt.attempted_at is not None
    assert db.get(Asset, original["id"]).sha256 == attempt.sha256


def test_fr034_every_attempt_is_recorded_separately(client, db, make_user):
    alice, bob = make_user("fr034_rep_a"), make_user("fr034_rep_b")
    upload(client, auth(alice), image=png(341))

    for _ in range(3):
        assert upload(client, auth(bob), image=png(341)).status_code == 409

    attempts = attempts_by(db, bob)
    assert len(attempts) == 3
    assert len({a.id for a in attempts}) == 3


def test_fr034_owner_reuploading_own_image_is_also_recorded(client, db, make_user):
    artist = make_user("fr034_self")
    upload(client, auth(artist), image=png(342))

    upload(client, auth(artist), image=png(342))

    assert len(attempts_by(db, artist)) == 1


def test_fr034_attempt_is_recorded_for_the_uploader_not_the_owner(client, db, make_user):
    alice, bob = make_user("fr034_who_a"), make_user("fr034_who_b")
    upload(client, auth(alice), image=png(343))

    upload(client, auth(bob), image=png(343))

    assert attempts_by(db, alice) == []
    assert len(attempts_by(db, bob)) == 1


def test_fr034_successful_upload_is_not_recorded_as_attempt(client, db, make_user):
    artist = make_user("fr034_ok")
    before = duplicate_attempt_count(db)

    assert upload(client, auth(artist), image=png(344)).status_code == 201

    assert duplicate_attempt_count(db) == before


@pytest.mark.parametrize(
    "fields",
    [
        {"image": b"not an image"},
        {"image": b""},
        {"title": "   "},
        {"description": "   "},
    ],
)
def test_fr034_other_rejections_are_not_recorded_as_duplicates(client, db, make_user, fields):
    artist = make_user("fr034_other")
    before = duplicate_attempt_count(db)

    res = upload(client, auth(artist), **{"image": png(345), **fields})

    assert res.status_code == 400
    assert duplicate_attempt_count(db) == before


def test_fr034_fingerprint_precheck_is_not_recorded(client, db, make_user):
    """Checking a hash before uploading is not an attempt to register it."""
    alice, bob = make_user("fr034_pre_a"), make_user("fr034_pre_b")
    asset = upload(client, auth(alice), image=png(346)).json()
    before = duplicate_attempt_count(db)

    client.get(f"/api/assets/fingerprint/{asset['sha256']}", headers=auth(bob))

    assert duplicate_attempt_count(db) == before


def test_fr034_recorded_attempt_is_visible_to_administrators(client, db, make_user):
    alice, bob, admin = make_user("fr034_adm_a"), make_user("fr034_adm_b"), make_user("fr034_adm")
    admin.role = "admin"
    db.commit()
    asset = upload(client, auth(alice), image=png(347)).json()
    upload(client, auth(bob), image=png(347))

    stats = client.get("/api/admin/stats", headers=auth(admin)).json()["duplicate_attempts"]

    assert stats["count"] == duplicate_attempt_count(db)
    latest = stats["recent"][0]
    assert (latest["nickname"], latest["sha256"]) == (bob.nickname, asset["sha256"])


# --- FR-035: the asset record is created only after the image passes the duplicate check ---


@pytest.fixture
def sql_log(db):
    """Every SQL statement the request sends, in order (upper-cased, whitespace collapsed)."""
    statements = []
    conn = db.connection()

    def log(conn, cursor, statement, parameters, context, executemany):
        statements.append(" ".join(statement.upper().split()))

    event.listen(conn, "before_cursor_execute", log)
    yield statements
    event.remove(conn, "before_cursor_execute", log)


def first_index(statements, prefix):
    return next(i for i, s in enumerate(statements) if s.startswith(prefix))


def is_duplicate_check(statement):
    return statement.startswith("SELECT ASSETS.ID") and "WHERE ASSETS.SHA256 =" in statement


def test_fr035_duplicate_check_runs_before_the_asset_insert(client, make_user, sql_log):
    artist = make_user("fr035_order")
    sql_log.clear()

    res = upload(client, auth(artist), image=png(350))

    assert res.status_code == 201, res.text
    check = next(i for i, s in enumerate(sql_log) if is_duplicate_check(s))
    insert_asset = first_index(sql_log, "INSERT INTO ASSETS")
    insert_owner = first_index(sql_log, "INSERT INTO OWNERSHIP_HISTORY")
    assert check < insert_asset < insert_owner


def test_fr035_duplicate_never_reaches_the_asset_insert(client, make_user, sql_log):
    """Not "insert and roll back": a known duplicate never even tries to insert."""
    alice, bob = make_user("fr035_dup_a"), make_user("fr035_dup_b")
    upload(client, auth(alice), image=png(351))
    sql_log.clear()

    res = upload(client, auth(bob), image=png(351))

    assert res.status_code == 409
    assert any(is_duplicate_check(s) for s in sql_log)
    assert not any(s.startswith("INSERT INTO ASSETS") for s in sql_log)
    assert not any(s.startswith("INSERT INTO OWNERSHIP_HISTORY") for s in sql_log)
    assert any(s.startswith("INSERT INTO DUPLICATE_ATTEMPTS") for s in sql_log)


def test_fr035_invalid_upload_never_reaches_the_database(client, make_user, sql_log):
    """Validation failures stop before the duplicate check and before any insert."""
    artist = make_user("fr035_invalid")
    sql_log.clear()

    res = upload(client, auth(artist), image=b"not an image")

    assert res.status_code == 400
    assert not any(is_duplicate_check(s) for s in sql_log)
    assert not any(s.startswith("INSERT") for s in sql_log)


def test_fr035_no_record_when_storing_the_file_fails(db, make_user, monkeypatch, tmp_path):
    """The file is stored after the check and before the insert; if it fails, no record."""
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    artist = make_user("fr035_disk")

    def disk_full(storage_key, data):
        raise OSError("No space left on device")

    monkeypatch.setattr(asset_service, "_store_file", disk_full)
    before = asset_count(db)

    with pytest.raises(OSError):
        asset_service.register_asset(db, artist.id, png(352), "Title", "Description")

    assert asset_count(db) == before


def test_fr035_asset_and_initial_ownership_are_created_together(db, make_user, monkeypatch, tmp_path):
    """One transaction: if the ownership record cannot be written, the asset is rolled back too."""
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    artist = make_user("fr035_atomic")

    def broken_history(**kwargs):
        raise RuntimeError("ownership_history insert failed")

    monkeypatch.setattr(asset_service, "OwnershipHistory", broken_history)
    assets, history = asset_count(db), ownership_count(db)

    with pytest.raises(RuntimeError):
        asset_service.register_asset(db, artist.id, png(353), "Title", "Description")

    assert asset_count(db) == assets
    assert ownership_count(db) == history
    digest = hashlib.sha256(png(353)).hexdigest()
    assert db.scalar(select(Asset.id).where(Asset.sha256 == digest)) is None


def test_fr035_after_a_failed_attempt_the_same_image_can_still_be_registered(
    client, db, make_user, monkeypatch
):
    """A failure after the check leaves no half-made asset that would block a retry."""
    artist = make_user("fr035_retry")

    def broken_history(**kwargs):
        raise RuntimeError("ownership_history insert failed")

    with monkeypatch.context() as patch:
        patch.setattr(asset_service, "OwnershipHistory", broken_history)
        with pytest.raises(RuntimeError):
            asset_service.register_asset(db, artist.id, png(354), "Title", "Description")

    res = upload(client, auth(artist), image=png(354))

    assert res.status_code == 201, res.text


# --- FR-036: the image hash is stored as part of the asset's permanent record ---


@pytest.fixture
def registered(client, make_user):
    """An asset registered through the API, plus its creator."""
    artist = make_user("fr036_artist")
    body = upload(client, auth(artist), image=png(360)).json()
    return body, artist


def stored_row(db, asset_id):
    """Read straight from the table, bypassing the ORM's cached objects."""
    return db.execute(
        text("SELECT sha256, storage_key FROM assets WHERE id = :id"), {"id": asset_id}
    ).one()


def test_fr036_hash_is_stored_in_the_asset_row(db, registered):
    body, _ = registered

    row = stored_row(db, body["id"])

    assert row.sha256 == hashlib.sha256(png(360)).hexdigest() == body["sha256"]
    assert row.storage_key == f"{row.sha256}.png"


def test_fr036_hash_is_returned_wherever_the_asset_is_shown(client, registered):
    body, artist = registered

    detail = client.get(f"/api/assets/{body['id']}", headers=auth(artist)).json()
    mine = client.get("/api/assets/mine", headers=auth(artist)).json()["items"]

    assert detail["sha256"] == body["sha256"]
    assert [a["sha256"] for a in mine if a["id"] == body["id"]] == [body["sha256"]]


def test_fr036_database_requires_a_hash_for_every_asset(db, make_user):
    artist = make_user("fr036_null")

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Asset(title="t", description="d", storage_key="x.png", creator_id=artist.id, owner_id=artist.id))
        db.flush()


def test_fr036_database_keeps_hashes_unique(db, registered):
    """Even code that skips the service cannot register the same hash twice."""
    body, artist = registered

    with pytest.raises(IntegrityError), db.begin_nested():
        db.add(Asset(
            sha256=body["sha256"], title="copy", description="d", storage_key="copy.png",
            creator_id=artist.id, owner_id=artist.id,
        ))
        db.flush()


@pytest.mark.parametrize(("field", "value"), [("sha256", "0" * 64), ("storage_key", "other.png")])
def test_fr036_hash_and_file_cannot_be_changed(db, registered, field, value):
    body, _ = registered
    asset = db.get(Asset, body["id"])
    original = stored_row(db, body["id"])

    setattr(asset, field, value)
    with pytest.raises(PermanentFieldChanged):
        db.commit()
    db.rollback()

    assert stored_row(db, body["id"]) == original


def test_fr036_change_is_caught_even_when_the_old_value_was_not_loaded(db, registered):
    body, _ = registered
    asset = db.get(Asset, body["id"])
    db.expire(asset)  # old value no longer in memory

    asset.sha256 = "f" * 64
    with pytest.raises(PermanentFieldChanged):
        db.flush()
    db.rollback()

    assert stored_row(db, body["id"]).sha256 == body["sha256"]


def test_fr036_writing_the_same_hash_again_is_allowed(db, registered):
    body, _ = registered
    asset = db.get(Asset, body["id"])

    asset.sha256 = body["sha256"]
    db.commit()

    assert stored_row(db, body["id"]).sha256 == body["sha256"]


def test_fr036_other_fields_can_still_change_and_the_hash_stays(db, registered, make_user):
    """Ownership changes (FR-038/041) and edits must keep working; the hash survives them."""
    body, _ = registered
    buyer = make_user("fr036_buyer")
    asset = db.get(Asset, body["id"])

    asset.owner_id = buyer.id
    asset.title = "Renamed"
    db.commit()

    db.expire_all()
    asset = db.get(Asset, body["id"])
    assert (asset.owner_id, asset.title) == (buyer.id, "Renamed")
    assert stored_row(db, body["id"]).sha256 == body["sha256"]


# --- FR-037: the uploading user is identified as the asset's creator ---


def give_wallet(db, user, balance):
    db.add(Wallet(user_id=user.id, balance=balance))
    db.commit()


def sell(client, seller, buyer, asset_id, price=10):
    """List the asset and buy it through the real market API (UC-07, UC-10)."""
    listing = client.post("/api/listings", json={"asset_id": asset_id, "price": price}, headers=auth(seller))
    assert listing.status_code == 201, listing.text
    res = client.post(
        f"/api/listings/{listing.json()['id']}/purchase", json={"expected_price": price}, headers=auth(buyer)
    )
    assert res.status_code == 200, res.text


def test_fr037_uploader_is_recorded_as_creator(client, db, make_user):
    artist = make_user("fr037_artist")

    res = upload(client, auth(artist), image=png(370))

    assert res.status_code == 201, res.text
    assert res.json()["creator"] == {"id": artist.id, "nickname": artist.nickname}
    assert db.get(Asset, res.json()["id"]).creator_id == artist.id


def test_fr037_each_user_is_creator_of_their_own_uploads(client, make_user):
    alice, bob = make_user("fr037_alice"), make_user("fr037_bob")

    a = upload(client, auth(alice), image=png(371)).json()
    b = upload(client, auth(bob), image=png(372)).json()

    assert a["creator"]["id"] == alice.id
    assert b["creator"]["id"] == bob.id


def test_fr037_creator_comes_from_the_token_not_from_the_request(client, make_user):
    """A client cannot name someone else as the creator (or owner) of its upload."""
    artist, victim = make_user("fr037_real"), make_user("fr037_victim")

    res = upload(
        client, auth(artist), image=png(373),
        creator_id=str(victim.id), owner_id=str(victim.id), creator=victim.nickname,
    )

    assert res.status_code == 201, res.text
    assert res.json()["creator"]["id"] == artist.id
    assert res.json()["owner"]["id"] == artist.id


def test_fr037_creator_stays_after_the_asset_is_sold(client, db, make_user):
    artist, buyer = make_user("fr037_seller"), make_user("fr037_buyer")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    asset_id = upload(client, auth(artist), image=png(374)).json()["id"]

    sell(client, artist, buyer, asset_id)

    detail = client.get(f"/api/assets/{asset_id}", headers=auth(buyer)).json()
    assert detail["owner"]["id"] == buyer.id
    assert detail["creator"]["id"] == artist.id
    # The new owner's collection still credits the original artist.
    mine = client.get("/api/assets/mine", headers=auth(buyer)).json()["items"]
    assert [a["creator"]["nickname"] for a in mine if a["id"] == asset_id] == [artist.nickname]


def test_fr037_profile_counts_created_assets_separately_from_owned(client, db, make_user):
    artist, buyer = make_user("fr037_count_a"), make_user("fr037_count_b")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    first = upload(client, auth(artist), image=png(375)).json()["id"]
    upload(client, auth(artist), image=png(376))

    sell(client, artist, buyer, first)

    seller_profile = client.get(f"/api/users/{artist.nickname}", headers=auth(buyer)).json()
    buyer_profile = client.get(f"/api/users/{buyer.nickname}", headers=auth(artist)).json()
    assert (seller_profile["created"], seller_profile["owned"]) == (2, 1)
    assert (buyer_profile["created"], buyer_profile["owned"]) == (0, 1)


def test_fr037_creator_cannot_be_changed(db, client, make_user):
    artist, other = make_user("fr037_perm_a"), make_user("fr037_perm_b")
    asset_id = upload(client, auth(artist), image=png(377)).json()["id"]
    asset = db.get(Asset, asset_id)

    asset.creator_id = other.id
    with pytest.raises(PermanentFieldChanged):
        db.commit()
    db.rollback()

    assert db.execute(text("SELECT creator_id FROM assets WHERE id = :id"), {"id": asset_id}).scalar() == artist.id


# --- FR-038: the uploading user is assigned as the asset's initial owner ---


def history_rows(db, asset_id):
    return db.scalars(
        select(OwnershipHistory).where(OwnershipHistory.asset_id == asset_id).order_by(OwnershipHistory.id)
    ).all()


def test_fr038_uploader_is_the_initial_owner(client, db, make_user):
    artist = make_user("fr038_artist")

    res = upload(client, auth(artist), image=png(380))

    assert res.status_code == 201, res.text
    assert res.json()["owner"] == {"id": artist.id, "nickname": artist.nickname}
    assert db.get(Asset, res.json()["id"]).owner_id == artist.id


def test_fr038_registration_writes_one_initial_ownership_record(client, db, make_user):
    artist = make_user("fr038_history")

    asset = upload(client, auth(artist), image=png(381)).json()

    [record] = history_rows(db, asset["id"])
    assert record.owner_id == artist.id
    assert record.ledger_transaction_id is None  # registered, not bought
    assert record.acquired_at is not None
    assert asset["history"] == [{
        "owner": {"id": artist.id, "nickname": artist.nickname},
        "acquired_at": asset["history"][0]["acquired_at"],
        "event": "registered",
        "price": None,
        "ledger_transaction_id": None,
    }]


def test_fr038_new_asset_is_in_the_uploaders_collection_only(client, make_user):
    artist, other = make_user("fr038_mine_a"), make_user("fr038_mine_b")

    asset_id = upload(client, auth(artist), image=png(382)).json()["id"]

    assert asset_id in [a["id"] for a in client.get("/api/assets/mine", headers=auth(artist)).json()["items"]]
    assert asset_id not in [a["id"] for a in client.get("/api/assets/mine", headers=auth(other)).json()["items"]]


def test_fr038_initial_ownership_costs_nothing_and_writes_no_ledger_entry(client, db, make_user):
    """Registering creates ownership; it is not a purchase, so no tokens move."""
    artist = make_user("fr038_free")
    give_wallet(db, artist, 25)
    transactions = db.scalar(select(func.count()).select_from(LedgerTransaction))

    upload(client, auth(artist), image=png(383))

    assert client.get("/api/wallet", headers=auth(artist)).json()["balance"] == 25
    assert db.scalar(select(func.count()).select_from(LedgerTransaction)) == transactions


def test_fr038_initial_owner_has_owner_rights(client, db, make_user):
    """The uploader can list the new asset for sale; nobody else can."""
    artist, other = make_user("fr038_rights_a"), make_user("fr038_rights_b")
    asset_id = upload(client, auth(artist), image=png(384)).json()["id"]

    stranger = client.post("/api/listings", json={"asset_id": asset_id, "price": 5}, headers=auth(other))
    owner = client.post("/api/listings", json={"asset_id": asset_id, "price": 5}, headers=auth(artist))

    assert stranger.status_code == 403
    assert stranger.json()["detail"] == "Only the current owner can list this asset"
    assert owner.status_code == 201, owner.text


# --- FR-039: every registered asset has exactly one current owner ---


def owners_holding(client, users, asset_id):
    """Which of `users` have the asset in their collection right now."""
    return [
        u.nickname
        for u in users
        if asset_id in [a["id"] for a in client.get("/api/assets/mine", headers=auth(u)).json()["items"]]
    ]


def test_fr039_owner_is_a_single_required_column(db):
    """One NOT NULL column with a foreign key: never zero owners, never two."""
    columns = db.execute(text(
        "SELECT column_name, is_nullable FROM information_schema.columns "
        "WHERE table_name = 'assets' AND column_name LIKE '%owner%'"
    )).all()

    assert [(c.column_name, c.is_nullable) for c in columns] == [("owner_id", "NO")]


def test_fr039_asset_cannot_be_left_without_an_owner(db, client, make_user):
    artist = make_user("fr039_null")
    asset_id = upload(client, auth(artist), image=png(390)).json()["id"]

    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("UPDATE assets SET owner_id = NULL WHERE id = :id"), {"id": asset_id})

    assert db.get(Asset, asset_id).owner_id == artist.id


def test_fr039_owner_must_be_an_existing_user(db, client, make_user):
    artist = make_user("fr039_fk")
    asset_id = upload(client, auth(artist), image=png(391)).json()["id"]

    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("UPDATE assets SET owner_id = -1 WHERE id = :id"), {"id": asset_id})


def test_fr039_new_asset_is_held_by_exactly_one_user(client, make_user):
    artist, a, b = make_user("fr039_new"), make_user("fr039_new_a"), make_user("fr039_new_b")

    asset_id = upload(client, auth(artist), image=png(392)).json()["id"]

    assert owners_holding(client, [artist, a, b], asset_id) == [artist.nickname]


def test_fr039_sale_moves_ownership_instead_of_copying_it(client, db, make_user):
    artist, buyer = make_user("fr039_sale_a"), make_user("fr039_sale_b")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    asset_id = upload(client, auth(artist), image=png(393)).json()["id"]

    sell(client, artist, buyer, asset_id)

    assert owners_holding(client, [artist, buyer], asset_id) == [buyer.nickname]


def test_fr039_one_owner_through_a_chain_of_resales(client, db, make_user):
    users = [make_user(f"fr039_chain_{i}") for i in range(4)]
    for u in users:
        give_wallet(db, u, 100)
    asset_id = upload(client, auth(users[0]), image=png(394)).json()["id"]

    for seller, buyer in zip(users, users[1:]):
        sell(client, seller, buyer, asset_id)
        assert owners_holding(client, users, asset_id) == [buyer.nickname]

    # The current owner is always the latest ownership record.
    db.expire_all()
    assert db.get(Asset, asset_id).owner_id == history_rows(db, asset_id)[-1].owner_id == users[-1].id


def test_fr039_asset_cannot_be_sold_twice(client, db, make_user):
    """Two buyers, one listing: the second purchase fails and the first buyer stays sole owner."""
    artist, first, second = make_user("fr039_twice_a"), make_user("fr039_twice_b"), make_user("fr039_twice_c")
    for u, balance in ((artist, 0), (first, 100), (second, 100)):
        give_wallet(db, u, balance)
    asset_id = upload(client, auth(artist), image=png(395)).json()["id"]
    listing_id = client.post("/api/listings", json={"asset_id": asset_id, "price": 10}, headers=auth(artist)).json()["id"]

    ok = client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 10}, headers=auth(first))
    late = client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 10}, headers=auth(second))

    assert ok.status_code == 200
    assert late.status_code == 409
    assert owners_holding(client, [artist, first, second], asset_id) == [first.nickname]
    assert client.get("/api/wallet", headers=auth(second)).json()["balance"] == 100


def test_fr039_former_owner_loses_owner_rights(client, db, make_user):
    artist, buyer = make_user("fr039_rights_a"), make_user("fr039_rights_b")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    asset_id = upload(client, auth(artist), image=png(396)).json()["id"]
    sell(client, artist, buyer, asset_id)

    former = client.post("/api/listings", json={"asset_id": asset_id, "price": 5}, headers=auth(artist))
    current = client.post("/api/listings", json={"asset_id": asset_id, "price": 5}, headers=auth(buyer))

    assert former.status_code == 403
    assert current.status_code == 201, current.text


# --- FR-040: the current owner of an asset is displayed ---


def test_fr040_asset_detail_shows_the_current_owner_to_any_user(client, make_user):
    artist, viewer = make_user("fr040_owner"), make_user("fr040_viewer")
    asset_id = upload(client, auth(artist), image=png(400)).json()["id"]

    res = client.get(f"/api/assets/{asset_id}", headers=auth(viewer))

    assert res.status_code == 200
    assert res.json()["owner"] == {"id": artist.id, "nickname": artist.nickname}


def test_fr040_owner_display_reveals_no_private_details(client, make_user):
    """Only id and nickname: no email, password hash, role or status."""
    artist, viewer = make_user("fr040_private"), make_user("fr040_private_v")
    asset_id = upload(client, auth(artist), image=png(401)).json()["id"]

    res = client.get(f"/api/assets/{asset_id}", headers=auth(viewer))

    assert set(res.json()["owner"]) == {"id", "nickname"}
    assert artist.email not in res.text
    for private in ("email", "password", "role", "status"):
        assert f'"{private}' not in res.text


def test_fr040_displayed_owner_follows_each_sale(client, db, make_user):
    users = [make_user(f"fr040_chain_{i}") for i in range(3)]
    for u in users:
        give_wallet(db, u, 100)
    asset_id = upload(client, auth(users[0]), image=png(402)).json()["id"]

    for seller, buyer in zip(users, users[1:]):
        sell(client, seller, buyer, asset_id)
        shown = client.get(f"/api/assets/{asset_id}", headers=auth(users[0])).json()["owner"]
        assert shown == {"id": buyer.id, "nickname": buyer.nickname}


def test_fr040_marketplace_shows_the_owner_as_seller(client, make_user):
    artist, viewer = make_user("fr040_market"), make_user("fr040_market_v")
    asset_id = upload(client, auth(artist), image=png(403), title="Fr040 Unique Lake").json()["id"]
    client.post("/api/listings", json={"asset_id": asset_id, "price": 7}, headers=auth(artist))

    items = client.get("/api/listings", params={"q": "Fr040 Unique Lake"}, headers=auth(viewer)).json()["items"]

    [item] = [i for i in items if i["asset"]["id"] == asset_id]
    assert item["seller"] == {"id": artist.id, "nickname": artist.nickname}


def test_fr040_fingerprint_precheck_names_the_current_owner(client, db, make_user):
    artist, buyer = make_user("fr040_pre_a"), make_user("fr040_pre_b")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    asset = upload(client, auth(artist), image=png(404)).json()
    sell(client, artist, buyer, asset["id"])

    match = client.get(f"/api/assets/fingerprint/{asset['sha256']}", headers=auth(artist)).json()["match"]

    assert match["owner"] == buyer.nickname


def test_fr040_owner_is_only_shown_to_signed_in_users(client, make_user):
    artist = make_user("fr040_auth")
    asset_id = upload(client, auth(artist), image=png(405)).json()["id"]

    assert client.get(f"/api/assets/{asset_id}").status_code == 401


def test_fr040_unknown_asset_is_404(client, make_user):
    viewer = make_user("fr040_404")

    res = client.get("/api/assets/999999999", headers=auth(viewer))

    assert res.status_code == 404
    assert res.json()["detail"] == "Asset not found"


# --- FR-041: previous ownership records are preserved after ownership changes ---


def history_snapshot(db, asset_id):
    """The stored rows, read with raw SQL so ORM caching cannot hide a change."""
    return db.execute(
        text(
            "SELECT id, owner_id, acquired_at, ledger_transaction_id FROM ownership_history "
            "WHERE asset_id = :id ORDER BY id"
        ),
        {"id": asset_id},
    ).all()


@pytest.fixture
def sold_once(client, db, make_user):
    """An asset registered by an artist and sold once to a buyer."""
    artist, buyer = make_user("fr041_artist"), make_user("fr041_buyer")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    asset_id = upload(client, auth(artist), image=png(410)).json()["id"]
    sell(client, artist, buyer, asset_id, price=30)
    return asset_id, artist, buyer


def test_fr041_sale_adds_a_record_and_keeps_the_previous_one(client, db, make_user):
    artist, buyer = make_user("fr041_keep_a"), make_user("fr041_keep_b")
    give_wallet(db, artist, 0)
    give_wallet(db, buyer, 100)
    asset_id = upload(client, auth(artist), image=png(411)).json()["id"]
    before = history_snapshot(db, asset_id)

    sell(client, artist, buyer, asset_id)

    after = history_snapshot(db, asset_id)
    assert after[: len(before)] == before  # the old row is byte-for-byte the same
    assert len(after) == len(before) + 1
    assert after[-1].owner_id == buyer.id and after[-1].ledger_transaction_id is not None


def test_fr041_every_owner_stays_in_the_history_through_resales(client, db, make_user):
    users = [make_user(f"fr041_chain_{i}") for i in range(4)]
    for u in users:
        give_wallet(db, u, 100)
    asset_id = upload(client, auth(users[0]), image=png(412)).json()["id"]
    snapshots = [history_snapshot(db, asset_id)]

    for seller, buyer in zip(users, users[1:]):
        sell(client, seller, buyer, asset_id)
        snapshots.append(history_snapshot(db, asset_id))

    for earlier, later in zip(snapshots, snapshots[1:]):
        assert later[: len(earlier)] == earlier
    assert [row.owner_id for row in snapshots[-1]] == [u.id for u in users]


def test_fr041_failed_purchase_leaves_the_history_untouched(client, db, make_user):
    artist, broke = make_user("fr041_fail_a"), make_user("fr041_fail_b")
    give_wallet(db, artist, 0)
    give_wallet(db, broke, 1)
    asset_id = upload(client, auth(artist), image=png(413)).json()["id"]
    listing_id = client.post("/api/listings", json={"asset_id": asset_id, "price": 50}, headers=auth(artist)).json()["id"]
    before = history_snapshot(db, asset_id)

    res = client.post(f"/api/listings/{listing_id}/purchase", json={"expected_price": 50}, headers=auth(broke))

    assert res.status_code != 200
    assert history_snapshot(db, asset_id) == before


def test_fr041_former_owner_still_appears_in_the_history(client, sold_once):
    asset_id, artist, buyer = sold_once

    items = client.get(f"/api/assets/{asset_id}/history", headers=auth(artist)).json()["items"]

    assert [(h["owner"]["id"], h["event"], h["price"]) for h in items] == [
        (artist.id, "registered", None),
        (buyer.id, "purchased", 30),
    ]


@pytest.mark.parametrize(
    "rewrite",
    [
        pytest.param(lambda first, second, buyer: setattr(first, "owner_id", buyer.id), id="erase-first-owner"),
        pytest.param(
            lambda first, second, buyer: setattr(first, "acquired_at", datetime(2000, 1, 1, tzinfo=timezone.utc)),
            id="backdate",
        ),
        pytest.param(
            lambda first, second, buyer: setattr(second, "ledger_transaction_id", None), id="hide-the-payment"
        ),
    ],
)
def test_fr041_past_record_cannot_be_edited(db, sold_once, rewrite):
    asset_id, _, buyer = sold_once
    before = history_snapshot(db, asset_id)
    registered, purchased = (db.get(OwnershipHistory, row.id) for row in before)

    rewrite(registered, purchased, buyer)
    with pytest.raises(OwnershipHistoryIsAppendOnly):
        db.commit()
    db.rollback()

    assert history_snapshot(db, asset_id) == before


def test_fr041_past_record_cannot_be_deleted(db, sold_once):
    asset_id, _, _ = sold_once
    before = history_snapshot(db, asset_id)

    db.delete(db.get(OwnershipHistory, before[0].id))
    with pytest.raises(OwnershipHistoryIsAppendOnly):
        db.commit()
    db.rollback()

    assert history_snapshot(db, asset_id) == before


def test_fr041_asset_with_history_cannot_be_deleted(db, sold_once):
    """Deleting the asset would take its provenance with it; the foreign key forbids it."""
    asset_id, _, _ = sold_once
    before = history_snapshot(db, asset_id)

    with pytest.raises(IntegrityError), db.begin_nested():
        db.execute(text("DELETE FROM assets WHERE id = :id"), {"id": asset_id})

    assert history_snapshot(db, asset_id) == before


# --- FR-042: the complete ownership history of an asset is displayed ---


def history_api(client, viewer, asset_id):
    res = client.get(f"/api/assets/{asset_id}/history", headers=auth(viewer))
    assert res.status_code == 200, res.text
    return res.json()["items"]


@pytest.fixture
def resold(client, db, make_user):
    """artist registers, then sells to a (25), a sells to b (40), b sells back to artist (55)."""
    artist, a, b = make_user("fr042_artist"), make_user("fr042_a"), make_user("fr042_b")
    for u in (artist, a, b):
        give_wallet(db, u, 100)
    asset_id = upload(client, auth(artist), image=png(420)).json()["id"]
    for seller, buyer, price in ((artist, a, 25), (a, b, 40), (b, artist, 55)):
        sell(client, seller, buyer, asset_id, price=price)
    return asset_id, artist, a, b


def test_fr042_history_lists_every_owner_oldest_first(client, resold):
    asset_id, artist, a, b = resold

    items = history_api(client, a, asset_id)

    assert [(h["owner"]["nickname"], h["event"], h["price"]) for h in items] == [
        (artist.nickname, "registered", None),
        (a.nickname, "purchased", 25),
        (b.nickname, "purchased", 40),
        (artist.nickname, "purchased", 55),  # a returning owner is listed again, not merged
    ]


def test_fr042_history_entries_are_in_time_order(client, resold):
    asset_id, artist, *_ = resold

    times = [h["acquired_at"] for h in history_api(client, artist, asset_id)]

    assert times == sorted(times)


def test_fr042_each_purchase_links_to_its_ledger_transaction(client, db, resold):
    asset_id, artist, *_ = resold

    items = history_api(client, artist, asset_id)

    assert items[0]["ledger_transaction_id"] is None
    tx_ids = [h["ledger_transaction_id"] for h in items[1:]]
    assert len(set(tx_ids)) == 3
    kinds = db.scalars(select(LedgerTransaction.kind).where(LedgerTransaction.id.in_(tx_ids))).all()
    assert kinds == ["purchase"] * 3


def test_fr042_history_matches_the_stored_records(client, db, resold):
    asset_id, artist, *_ = resold

    items = history_api(client, artist, asset_id)

    assert [(h["owner"]["id"], h["ledger_transaction_id"]) for h in items] == [
        (row.owner_id, row.ledger_transaction_id) for row in history_snapshot(db, asset_id)
    ]


def test_fr042_asset_detail_includes_the_same_history(client, resold):
    asset_id, artist, *_ = resold

    detail = client.get(f"/api/assets/{asset_id}", headers=auth(artist)).json()

    assert detail["history"] == history_api(client, artist, asset_id)
    assert detail["owner"]["id"] == detail["history"][-1]["owner"]["id"]  # last entry = current owner


def test_fr042_any_signed_in_user_can_see_the_history(client, make_user, resold):
    asset_id, *_ = resold
    stranger = make_user("fr042_stranger")

    assert len(history_api(client, stranger, asset_id)) == 4


def test_fr042_history_shows_owners_without_private_details(client, resold):
    asset_id, artist, *_ = resold

    items = history_api(client, artist, asset_id)

    assert all(set(h["owner"]) == {"id", "nickname"} for h in items)
    assert set(items[0]) == {"owner", "acquired_at", "event", "price", "ledger_transaction_id"}


def test_fr042_listing_changes_are_not_ownership_changes(client, make_user):
    """Listing, repricing and unlisting move nothing, so they add nothing to the history."""
    artist = make_user("fr042_listing")
    asset_id = upload(client, auth(artist), image=png(421)).json()["id"]
    listing_id = client.post("/api/listings", json={"asset_id": asset_id, "price": 10}, headers=auth(artist)).json()["id"]
    client.patch(f"/api/listings/{listing_id}", json={"price": 20}, headers=auth(artist))
    client.delete(f"/api/listings/{listing_id}", headers=auth(artist))

    assert [h["event"] for h in history_api(client, artist, asset_id)] == ["registered"]


def test_fr042_history_requires_sign_in(client, make_user):
    artist = make_user("fr042_auth")
    asset_id = upload(client, auth(artist), image=png(422)).json()["id"]

    assert client.get(f"/api/assets/{asset_id}/history").status_code == 401


def test_fr042_history_of_unknown_asset_is_404(client, make_user):
    viewer = make_user("fr042_404")

    res = client.get("/api/assets/999999999/history", headers=auth(viewer))

    assert res.status_code == 404


def test_fr042_history_is_shown_even_if_the_image_file_is_missing(client, db, make_user, tmp_path):
    """Provenance lives in the database; a lost or moved image file must not hide it."""
    artist = make_user("fr042_nofile")
    asset_id = upload(client, auth(artist), image=png(423)).json()["id"]
    (tmp_path / db.get(Asset, asset_id).storage_key).unlink()

    res = client.get(f"/api/assets/{asset_id}/history", headers=auth(artist))

    assert res.status_code == 200, res.text
    assert [h["event"] for h in res.json()["items"]] == ["registered"]
    assert client.get(f"/api/assets/{asset_id}/image").status_code == 404  # only the image is gone


# --- FR-043: all assets currently owned by the authenticated user are displayed ---


def mine(client, user):
    res = client.get("/api/assets/mine", headers=auth(user))
    assert res.status_code == 200, res.text
    return res.json()["items"]


def test_fr043_new_user_has_an_empty_collection(client, make_user):
    newcomer = make_user("fr043_new")

    assert mine(client, newcomer) == []


def test_fr043_collection_lists_every_owned_asset_newest_first(client, make_user):
    artist = make_user("fr043_all")
    ids = [upload(client, auth(artist), image=png(seed)).json()["id"] for seed in range(430, 435)]

    assert [a["id"] for a in mine(client, artist)] == list(reversed(ids))


def test_fr043_collection_is_not_truncated(client, make_user):
    """'All' assets: no hidden page size cuts the list short."""
    artist = make_user("fr043_many")
    ids = {upload(client, auth(artist), image=png(seed)).json()["id"] for seed in range(1000, 1060)}

    assert {a["id"] for a in mine(client, artist)} == ids


def test_fr043_collection_reflects_purchases_and_sales(client, db, make_user):
    """Bought assets appear (even though someone else created them); sold ones disappear."""
    artist, collector = make_user("fr043_trade_a"), make_user("fr043_trade_b")
    give_wallet(db, artist, 0)
    give_wallet(db, collector, 100)
    kept = upload(client, auth(artist), image=png(436)).json()["id"]
    sold = upload(client, auth(artist), image=png(437)).json()["id"]

    sell(client, artist, collector, sold)

    assert [a["id"] for a in mine(client, artist)] == [kept]
    [bought] = mine(client, collector)
    assert bought["id"] == sold
    assert bought["owner"]["id"] == collector.id
    assert bought["creator"]["id"] == artist.id


def test_fr043_collection_shows_only_the_signed_in_users_assets(client, make_user):
    alice, bob = make_user("fr043_alice"), make_user("fr043_bob")
    alices = upload(client, auth(alice), image=png(438)).json()["id"]
    bobs = upload(client, auth(bob), image=png(439)).json()["id"]

    assert [a["id"] for a in mine(client, alice)] == [alices]
    assert [a["id"] for a in mine(client, bob)] == [bobs]


def test_fr043_collection_item_has_what_the_page_needs(client, make_user):
    artist = make_user("fr043_card")
    asset = upload(client, auth(artist), image=png(440), title="Card", description="Desc").json()

    [item] = mine(client, artist)

    assert item["id"] == asset["id"]
    assert (item["title"], item["description"]) == ("Card", "Desc")
    assert item["sha256"] == asset["sha256"]
    assert item["image_url"] == f"/api/assets/{asset['id']}/image"
    assert item["owner"] == item["creator"] == {"id": artist.id, "nickname": artist.nickname}
    assert item["listing"] is None


def test_fr043_collection_shows_which_assets_are_listed(client, make_user):
    artist = make_user("fr043_listed")
    listed = upload(client, auth(artist), image=png(441)).json()["id"]
    unlisted = upload(client, auth(artist), image=png(442)).json()["id"]
    listing_id = client.post("/api/listings", json={"asset_id": listed, "price": 12}, headers=auth(artist)).json()["id"]

    by_id = {a["id"]: a for a in mine(client, artist)}

    assert by_id[listed]["listing"]["id"] == listing_id
    assert by_id[listed]["listing"]["price"] == 12
    assert by_id[unlisted]["listing"] is None


def test_fr043_listed_asset_is_still_owned_until_sold(client, make_user):
    """Putting an asset up for sale does not remove it from the collection."""
    artist = make_user("fr043_still")
    asset_id = upload(client, auth(artist), image=png(443)).json()["id"]
    client.post("/api/listings", json={"asset_id": asset_id, "price": 5}, headers=auth(artist))

    assert [a["id"] for a in mine(client, artist)] == [asset_id]


def test_fr043_collection_requires_sign_in(client):
    assert client.get("/api/assets/mine").status_code == 401


def test_fr043_collection_works_even_if_an_image_file_is_missing(client, db, make_user, tmp_path):
    artist = make_user("fr043_nofile")
    asset_id = upload(client, auth(artist), image=png(444)).json()["id"]
    (tmp_path / db.get(Asset, asset_id).storage_key).unlink()

    assert [a["id"] for a in mine(client, artist)] == [asset_id]
