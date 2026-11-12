"""MarketplaceService: listings and purchases (UC-07 .. UC-10)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.models.asset import Asset, OwnershipHistory
from app.models.ledger import LedgerTransaction
from app.models.listing import Listing
from app.models.user import User
from app.services import friend_service, wallet_service


class ListingNotFound(LookupError):
    pass


class NotOwner(PermissionError):
    """Only the asset's current owner / the listing's seller may do this (FR-046, FR-050, FR-051)."""


class ListingConflict(Exception):
    """The listing is no longer active, the asset is already listed, or the price changed."""


class InvalidListing(ValueError):
    pass


def create_listing(db: Session, user_id: int, asset_id: int, price: int) -> Listing:
    """UC-07: the current owner lists an asset for a token price (FR-044, FR-045)."""
    if price <= 0:
        raise InvalidListing("Price must be a positive number of tokens")
    try:
        asset = db.scalar(
            select(Asset).where(Asset.id == asset_id).with_for_update().execution_options(populate_existing=True)
        )
        if asset is None:
            raise ListingNotFound(asset_id)
        if asset.owner_id != user_id:
            raise NotOwner("Only the current owner can list this asset")  # FR-046
        listing = Listing(asset_id=asset.id, seller_id=user_id, price=price, status="active")
        db.add(listing)
        db.commit()
        return listing
    except IntegrityError:
        db.rollback()  # partial unique index: one active listing per asset
        raise ListingConflict("This asset is already listed") from None
    except Exception:
        db.rollback()
        raise


def _locked_listing(db: Session, listing_id: int) -> Listing:
    listing = db.scalar(
        select(Listing)
        .where(Listing.id == listing_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if listing is None:
        raise ListingNotFound(listing_id)
    return listing


def update_price(db: Session, user_id: int, listing_id: int, price: int) -> Listing:
    """Only the seller may change an active listing (FR-050)."""
    if price <= 0:
        raise InvalidListing("Price must be a positive number of tokens")
    try:
        listing = _locked_listing(db, listing_id)
        if listing.seller_id != user_id:
            raise NotOwner("Only the seller can change this listing")
        if listing.status != "active":
            raise ListingConflict("This listing is no longer active")
        listing.price = price
        db.commit()
        return listing
    except Exception:
        db.rollback()
        raise


def cancel_listing(db: Session, user_id: int, listing_id: int) -> Listing:
    """UC-09: only the seller may delete an active listing (FR-049, FR-051)."""
    try:
        listing = _locked_listing(db, listing_id)
        if listing.seller_id != user_id:
            raise NotOwner("Only the seller can remove this listing")
        if listing.status != "active":
            raise ListingConflict("This listing is no longer active")
        listing.status = "cancelled"
        db.commit()
        return listing
    except Exception:
        db.rollback()
        raise


def purchase(
    db: Session, buyer_id: int, listing_id: int, expected_price: int | None = None
) -> LedgerTransaction:
    """UC-10, the heart of the project (FR-052 .. FR-064).

    One database transaction: lock listing -> lock asset -> lock both wallets
    (inside wallet_service._move) -> debit, credit, ledger record -> ownership
    change + provenance -> listing sold. Any failure rolls all of it back
    (FR-059, FR-062). A second buyer blocks on the listing lock, then sees
    status 'sold' and is rejected (FR-063, FR-064).

    `expected_price` is the price the buyer confirmed (FR-052): if the seller
    changed it in the meantime the purchase is refused instead of charging a
    different amount.
    """
    try:
        listing = _locked_listing(db, listing_id)
        if listing.status != "active":
            raise ListingConflict("This listing is no longer available")  # FR-053, FR-064
        if listing.seller_id == buyer_id:
            raise InvalidListing("You already own this. Buying it from yourself is called 'wash trading'.")
        if expected_price is not None and expected_price != listing.price:
            raise ListingConflict("The price changed; review it and confirm again")

        asset = db.scalar(
            select(Asset)
            .where(Asset.id == listing.asset_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if asset is None or asset.owner_id != listing.seller_id:
            raise ListingConflict("The seller no longer owns this asset")  # FR-054

        # FR-055..057: raises InsufficientFunds when the buyer can't afford it.
        tx = wallet_service._move(db, buyer_id, listing.seller_id, listing.price, kind="purchase")

        asset.owner_id = buyer_id  # FR-058
        db.add(OwnershipHistory(asset_id=asset.id, owner_id=buyer_id, ledger_transaction_id=tx.id))  # FR-061
        listing.status = "sold"  # FR-060
        db.commit()
        return tx
    except Exception:
        db.rollback()
        raise


def browse(
    db: Session,
    viewer_id: int | None,
    q: str | None = None,
    view: str = "all",
    sort: str = "newest",
    limit: int = 60,
) -> list[dict]:
    """UC-08: active listings, optionally searched by title or artist (FR-047, FR-048).

    view: all | new (listed in the last 7 days) | affordable (price <= balance)
          | friends (listed by the viewer's friends)
    """
    seller, creator = aliased(User), aliased(User)
    stmt = (
        select(Listing, Asset, seller.nickname.label("seller"), creator.nickname.label("creator"))
        .join(Asset, Asset.id == Listing.asset_id)
        .join(seller, seller.id == Listing.seller_id)
        .join(creator, creator.id == Asset.creator_id)
        .where(Listing.status == "active")
    )
    if q and q.strip():
        term = q.strip().lstrip("@")
        pattern = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(
                Asset.title.ilike(pattern, escape="\\"),
                creator.nickname.ilike(pattern, escape="\\"),
                seller.nickname.ilike(pattern, escape="\\"),
            )
        )
    if view == "new":
        stmt = stmt.where(Listing.created_at >= datetime.now(timezone.utc) - timedelta(days=7))
    elif view == "affordable" and viewer_id is not None:
        balance = wallet_service.get_balance(db, viewer_id)
        stmt = stmt.where(Listing.price <= balance)
    elif view == "friends" and viewer_id is not None:
        stmt = stmt.where(Listing.seller_id.in_(friend_service.friend_ids(db, viewer_id) or [-1]))

    order = {
        "price_asc": (Listing.price.asc(), Listing.id.desc()),
        "price_desc": (Listing.price.desc(), Listing.id.desc()),
    }.get(sort, (Listing.id.desc(),))
    rows = db.execute(stmt.order_by(*order).limit(limit)).all()
    return [
        {
            "id": r.Listing.id,
            "price": r.Listing.price,
            "created_at": r.Listing.created_at,
            "seller": {"id": r.Listing.seller_id, "nickname": r.seller},
            "asset": {
                "id": r.Asset.id,
                "title": r.Asset.title,
                "sha256": r.Asset.sha256,
                "image_url": f"/api/assets/{r.Asset.id}/image",
                "creator": {"id": r.Asset.creator_id, "nickname": r.creator},
            },
        }
        for r in rows
    ]
