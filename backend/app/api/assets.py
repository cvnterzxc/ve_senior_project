from fastapi import APIRouter

from app.api.errors import not_implemented

router = APIRouter(prefix="/assets", tags=["assets"])


@router.post("")
def create_asset():
    raise not_implemented("UC-06 register asset")


@router.get("/mine")
def my_collection():
    raise not_implemented("UC-11 personal collection")


@router.get("/{asset_id}/history")
def ownership_history(asset_id: int):
    raise not_implemented("UC-12 ownership history")
