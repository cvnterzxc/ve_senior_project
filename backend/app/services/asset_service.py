"""AssetService: upload, fingerprint, duplicate detection (UC-06)."""

import hashlib

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/webp", "image/gif"}


def compute_image_hash(data: bytes) -> str:
    """SHA-256 of the raw file bytes: the asset's permanent fingerprint (FR-031)."""
    return hashlib.sha256(data).hexdigest()


def register_asset(db, user_id: int, data: bytes, content_type: str, title: str, description: str):
    """Follows the UC-06 sequence diagram.

    TODO:
      validateFile()   -> content_type in ALLOWED_CONTENT_TYPES, size limit
      computeHash()    -> compute_image_hash(data)
      findAssetByHash  -> if exists: insert DuplicateAttempt, raise Conflict (409)
      storeFile()      -> write bytes to settings.storage_dir/<hash>
      with db.begin():
          insert Asset(owner_id=creator_id=user_id)
          insert OwnershipHistory(initial owner)
    The UNIQUE constraint on assets.sha256 also catches two simultaneous
    uploads of the same image; turn that IntegrityError into a 409 too.
    """
    raise NotImplementedError
