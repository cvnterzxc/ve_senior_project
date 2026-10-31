from fastapi import APIRouter

from app.api.errors import not_implemented

router = APIRouter(prefix="/listings", tags=["marketplace"])


@router.get("")
def browse_listings(q: str | None = None):
    raise not_implemented("UC-08 browse and search")


@router.post("")
def create_listing():
    raise not_implemented("UC-07 create listing")


@router.delete("/{listing_id}")
def delete_listing(listing_id: int):
    raise not_implemented("UC-09 delete listing")


@router.post("/{listing_id}/purchase")
def purchase(listing_id: int):
    raise not_implemented("UC-10 purchase")
