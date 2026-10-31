"""MarketplaceService: listings and purchases (UC-07 .. UC-10)."""


def create_listing(db, user_id: int, asset_id: int, price: int):
    """TODO: check asset.owner_id == user_id (FR-044, FR-046), insert active listing."""
    raise NotImplementedError


def cancel_listing(db, user_id: int, listing_id: int):
    """TODO: only the seller may cancel an active listing (FR-049, FR-051)."""
    raise NotImplementedError


def purchase(db, buyer_id: int, listing_id: int):
    """The heart of the project (UC-10, FR-052..064).

    TODO, all inside one `with db.begin():`
      1. SELECT listing FOR UPDATE; must be 'active'          (FR-053)
      2. SELECT asset FOR UPDATE; owner must still be seller  (FR-054)
      3. lock buyer + seller wallets ORDER BY id FOR UPDATE
      4. buyer.balance >= price, else raise                   (FR-055)
      5. debit buyer, credit seller, record ledger purchase   (FR-056, FR-057)
      6. asset.owner_id = buyer; append OwnershipHistory      (FR-058, FR-061)
      7. listing.status = 'sold'                              (FR-060)
    A second buyer blocks on step 1 and then sees status 'sold' (FR-063, FR-064).
    """
    raise NotImplementedError
