from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.wallet import WALLET_ERRORS, wallet_http_error
from app.api.wallet_schemas import Amount
from app.core.db import get_db
from app.models.user import User
from app.services import ledger_service, market_service, wallet_service

router = APIRouter(prefix="/listings", tags=["marketplace"], dependencies=[Depends(get_current_user)])


class ListingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: int
    price: Amount  # FR-045


class ListingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    price: Amount


class PurchaseRequest(BaseModel):
    """FR-052: the buyer confirms the price they were shown."""

    model_config = ConfigDict(extra="forbid")
    expected_price: Amount


def market_http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, market_service.ListingNotFound):
        return HTTPException(status_code=404, detail="Listing not found")
    if isinstance(exc, market_service.NotOwner):
        return HTTPException(status_code=403, detail=str(exc))
    if isinstance(exc, market_service.ListingConflict):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, market_service.InvalidListing):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, WALLET_ERRORS):
        return wallet_http_error(exc)
    raise exc


MARKET_ERRORS = (
    market_service.ListingNotFound,
    market_service.NotOwner,
    market_service.ListingConflict,
    market_service.InvalidListing,
    *WALLET_ERRORS,
)


def _listing(listing) -> dict:
    return {
        "id": listing.id,
        "asset_id": listing.asset_id,
        "seller_id": listing.seller_id,
        "price": listing.price,
        "status": listing.status,
        "created_at": listing.created_at,
    }


@router.get("")
def browse_listings(
    q: str | None = Query(None, max_length=100),
    view: Literal["all", "new", "affordable", "friends"] = "all",
    sort: Literal["newest", "price_asc", "price_desc"] = "newest",
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """UC-08: browse and search active listings (FR-047, FR-048)."""
    try:
        items = market_service.browse(db, user.id, q=q, view=view, sort=sort)
    except MARKET_ERRORS as exc:
        raise market_http_error(exc) from None
    return {"items": items}


@router.post("", status_code=201)
def create_listing(body: ListingCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """UC-07: list an owned asset for sale."""
    try:
        return _listing(market_service.create_listing(db, user.id, body.asset_id, body.price))
    except MARKET_ERRORS as exc:
        raise market_http_error(exc) from None


@router.patch("/{listing_id}")
def update_listing(
    listing_id: int, body: ListingUpdate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    try:
        return _listing(market_service.update_price(db, user.id, listing_id, body.price))
    except MARKET_ERRORS as exc:
        raise market_http_error(exc) from None


@router.delete("/{listing_id}")
def delete_listing(listing_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """UC-09: the seller takes the listing down."""
    try:
        return _listing(market_service.cancel_listing(db, user.id, listing_id))
    except MARKET_ERRORS as exc:
        raise market_http_error(exc) from None


@router.post("/{listing_id}/purchase")
def purchase(
    listing_id: int, body: PurchaseRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """UC-10: atomic purchase. Returns the ledger record and the new balance."""
    try:
        tx = market_service.purchase(db, user.id, listing_id, body.expected_price)
    except MARKET_ERRORS as exc:
        raise market_http_error(exc) from None
    return {
        "transaction": ledger_service.describe_transactions(db, [tx.id])[tx.id],
        "balance": wallet_service.get_balance(db, user.id),
    }
