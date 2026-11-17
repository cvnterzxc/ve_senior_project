import re

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.core.db import get_db
from app.models.user import User
from app.services import asset_service

router = APIRouter(prefix="/assets", tags=["assets"])

SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Asset not found")


@router.post("", status_code=201)
async def create_asset(
    image: UploadFile = File(...),
    title: str = Form(..., max_length=200),
    description: str = Form(..., max_length=5000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """UC-06: upload an image, fingerprint it and register it as a 1-of-1 asset."""
    data = await image.read(asset_service.MAX_IMAGE_BYTES + 1)
    try:
        asset = asset_service.register_asset(db, user.id, data, title, description)
    except asset_service.InvalidAsset as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except asset_service.DuplicateAsset as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": "This image is already registered", "asset_id": exc.asset_id},
        ) from None
    return asset_service.get_asset(db, asset.id)


@router.get("/fingerprint/{sha256}")
def check_fingerprint(sha256: str, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Pre-check for the Create page; the binding check happens again on upload."""
    if not SHA256_RE.match(sha256):
        raise HTTPException(status_code=400, detail="Not a SHA-256 hex digest")
    match = asset_service.find_by_hash(db, sha256)
    return {"registered": match is not None, "match": match}


@router.get("/mine")
def my_collection(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """UC-11: assets the signed-in user currently owns (FR-043)."""
    return {"items": asset_service.owned_by(db, user.id)}


@router.get("/{asset_id}")
def asset_detail(asset_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """One asset with its current owner, active listing and ownership history."""
    try:
        return asset_service.get_asset(db, asset_id)
    except asset_service.AssetNotFound:
        raise _not_found() from None


@router.get("/{asset_id}/history")
def ownership_history(asset_id: int, _: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """UC-12: current and previous owners, oldest first (FR-042)."""
    # Checks the database, not the image file: provenance stays visible even if
    # the stored file is missing.
    if not asset_service.asset_exists(db, asset_id):
        raise _not_found()
    return {"items": asset_service.ownership_history(db, asset_id)}


@router.get("/{asset_id}/image")
def asset_image(asset_id: int, db: Session = Depends(get_db)):
    """The image file. Public so <img> tags work; the file is named by its hash,
    so it never changes and can be cached forever."""
    try:
        path, media_type = asset_service.image_file(db, asset_id)
    except asset_service.AssetNotFound:
        raise _not_found() from None
    return FileResponse(
        path,
        media_type=media_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "X-Content-Type-Options": "nosniff",
        },
    )
