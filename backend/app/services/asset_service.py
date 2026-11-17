"""AssetService: upload, fingerprint, duplicate detection, ownership (UC-06, UC-11, UC-12)."""

import hashlib
import os
from pathlib import Path

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.config import settings
from app.models.asset import Asset, DuplicateAttempt, OwnershipHistory
from app.models.listing import Listing
from app.models.user import User

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
MAX_IMAGE_BYTES = 10 * 1024 * 1024

# The browser's Content-Type header is only a claim, so the real type is read
# from the file's first bytes. The extension is stored in the storage key.
_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpg"),
    (b"GIF87a", "gif"),
    (b"GIF89a", "gif"),
)
MEDIA_TYPES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}


class InvalidAsset(ValueError):
    """Missing title/description, or a file that is not a supported image."""


class DuplicateAsset(Exception):
    """The image's hash is already registered (FR-033)."""

    def __init__(self, asset_id: int | None):
        super().__init__("This image is already registered")
        self.asset_id = asset_id


class AssetNotFound(LookupError):
    pass


def compute_image_hash(data: bytes) -> str:
    """SHA-256 of the raw file bytes: the asset's permanent fingerprint (FR-031)."""
    return hashlib.sha256(data).hexdigest()


def sniff_image_type(data: bytes) -> str | None:
    """File extension for a supported image, judged by its magic bytes."""
    for signature, ext in _SIGNATURES:
        if data.startswith(signature):
            return ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def storage_path(storage_key: str) -> Path:
    return Path(settings.storage_dir) / storage_key


def _store_file(storage_key: str, data: bytes) -> None:
    """storeFile(): write once; the name is the hash, so a rewrite is identical."""
    path = storage_path(storage_key)
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".part")
    tmp.write_bytes(data)
    os.replace(tmp, path)  # atomic: readers never see half a file


def _record_duplicate(db: Session, user_id: int, digest: str) -> None:
    """FR-034: the rejected attempt is kept even though the upload is refused."""
    db.add(DuplicateAttempt(user_id=user_id, sha256=digest))
    db.commit()


def find_by_hash(db: Session, digest: str) -> dict | None:
    """Pre-upload check for the Create page: is this fingerprint already taken?"""
    owner = aliased(User)
    row = db.execute(
        select(Asset.id, Asset.title, owner.nickname)
        .join(owner, owner.id == Asset.owner_id)
        .where(Asset.sha256 == digest.lower())
    ).first()
    if row is None:
        return None
    return {"asset_id": row.id, "title": row.title, "owner": row.nickname}


def register_asset(
    db: Session, user_id: int, data: bytes, title: str, description: str
) -> Asset:
    """Follows the UC-06 sequence diagram.

    validateFile -> computeHash -> findAssetByHash -> (duplicate: record + reject)
    -> storeFile -> one transaction: insert asset + initial ownership record.
    """
    title, description = title.strip(), description.strip()
    if not title:
        raise InvalidAsset("Title is required")  # FR-029
    if not description:
        raise InvalidAsset("Description is required")  # FR-030
    if len(title) > 200:
        raise InvalidAsset("Title must be at most 200 characters")
    if not data:
        raise InvalidAsset("The file is empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise InvalidAsset("Images must be 10 MB or smaller")
    ext = sniff_image_type(data)
    if ext is None:
        raise InvalidAsset("Upload a PNG, JPEG, WebP or GIF image")

    digest = compute_image_hash(data)  # FR-031
    existing = db.scalar(select(Asset.id).where(Asset.sha256 == digest))  # FR-032
    if existing is not None:
        _record_duplicate(db, user_id, digest)
        raise DuplicateAsset(existing)  # FR-033

    storage_key = f"{digest}.{ext}"
    _store_file(storage_key, data)

    try:
        # FR-035: the record is created only after the duplicate check passed.
        asset = Asset(
            sha256=digest,  # FR-036
            title=title,
            description=description,
            storage_key=storage_key,
            creator_id=user_id,  # FR-037
            owner_id=user_id,  # FR-038
        )
        db.add(asset)
        db.flush()
        db.add(OwnershipHistory(asset_id=asset.id, owner_id=user_id))
        db.commit()
        return asset
    except IntegrityError:
        # Two people uploaded the same image at the same moment: the UNIQUE
        # constraint on sha256 lets exactly one of them through.
        db.rollback()
        _record_duplicate(db, user_id, digest)
        raise DuplicateAsset(db.scalar(select(Asset.id).where(Asset.sha256 == digest))) from None
    except Exception:
        db.rollback()
        raise


def _asset_query() -> Select:
    creator, owner = aliased(User), aliased(User)
    return (
        select(
            Asset,
            creator.nickname.label("creator_nickname"),
            owner.nickname.label("owner_nickname"),
            Listing.id.label("listing_id"),
            Listing.price.label("listing_price"),
            Listing.created_at.label("listed_at"),
        )
        .join(creator, creator.id == Asset.creator_id)
        .join(owner, owner.id == Asset.owner_id)
        .outerjoin(Listing, (Listing.asset_id == Asset.id) & (Listing.status == "active"))
    )


def _card(row) -> dict:
    asset = row.Asset
    return {
        "id": asset.id,
        "title": asset.title,
        "description": asset.description,
        "sha256": asset.sha256,
        "image_url": f"/api/assets/{asset.id}/image",
        "created_at": asset.created_at,
        "creator": {"id": asset.creator_id, "nickname": row.creator_nickname},
        "owner": {"id": asset.owner_id, "nickname": row.owner_nickname},  # FR-040
        "listing": (
            {"id": row.listing_id, "price": row.listing_price, "created_at": row.listed_at}
            if row.listing_id is not None
            else None
        ),
    }


def owned_by(db: Session, user_id: int) -> list[dict]:
    """UC-11: every asset the user currently owns, newest first (FR-043)."""
    rows = db.execute(
        _asset_query().where(Asset.owner_id == user_id).order_by(Asset.id.desc())
    ).all()
    return [_card(row) for row in rows]


def get_asset(db: Session, asset_id: int) -> dict:
    row = db.execute(_asset_query().where(Asset.id == asset_id)).first()
    if row is None:
        raise AssetNotFound(asset_id)
    card = _card(row)
    card["history"] = ownership_history(db, asset_id)
    return card


def asset_exists(db: Session, asset_id: int) -> bool:
    return db.scalar(select(Asset.id).where(Asset.id == asset_id)) is not None


def ownership_history(db: Session, asset_id: int) -> list[dict]:
    """UC-12: every owner in order, oldest first (FR-041, FR-042)."""
    from app.models.ledger import LedgerEntry  # local: avoids a cycle at import time

    rows = db.execute(
        select(
            OwnershipHistory.id,
            OwnershipHistory.acquired_at,
            OwnershipHistory.ledger_transaction_id,
            User.id.label("user_id"),
            User.nickname,
            # The positive side of the purchase is what the seller received.
            select(func.max(LedgerEntry.amount))
            .where(LedgerEntry.transaction_id == OwnershipHistory.ledger_transaction_id)
            .scalar_subquery()
            .label("price"),
        )
        .join(User, User.id == OwnershipHistory.owner_id)
        .where(OwnershipHistory.asset_id == asset_id)
        .order_by(OwnershipHistory.id)
    ).all()
    return [
        {
            "owner": {"id": r.user_id, "nickname": r.nickname},
            "acquired_at": r.acquired_at,
            "event": "registered" if r.ledger_transaction_id is None else "purchased",
            "price": r.price,
            "ledger_transaction_id": r.ledger_transaction_id,
        }
        for r in rows
    ]


def image_file(db: Session, asset_id: int) -> tuple[Path, str]:
    storage_key = db.scalar(select(Asset.storage_key).where(Asset.id == asset_id))
    if storage_key is None:
        raise AssetNotFound(asset_id)
    path = storage_path(storage_key)
    if not path.is_file():
        raise AssetNotFound(asset_id)
    return path, MEDIA_TYPES.get(storage_key.rsplit(".", 1)[-1], "application/octet-stream")


def counts_for(db: Session, user_ids: list[int]) -> dict[int, dict]:
    """Owned and created counts per user, for friend and profile cards."""
    if not user_ids:
        return {}
    owned = dict(
        db.execute(
            select(Asset.owner_id, func.count()).where(Asset.owner_id.in_(user_ids)).group_by(Asset.owner_id)
        ).all()
    )
    created = dict(
        db.execute(
            select(Asset.creator_id, func.count())
            .where(Asset.creator_id.in_(user_ids))
            .group_by(Asset.creator_id)
        ).all()
    )
    return {uid: {"owned": owned.get(uid, 0), "created": created.get(uid, 0)} for uid in user_ids}
