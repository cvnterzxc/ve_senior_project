"""Importing every model here registers it on Base.metadata."""

from app.models.asset import Asset, DuplicateAttempt, OwnershipHistory
from app.models.friendship import Friendship
from app.models.ledger import LedgerEntry, LedgerTransaction
from app.models.listing import Listing
from app.models.transfer import TransferRequest
from app.models.user import User, VerificationCode
from app.models.wallet import Wallet

__all__ = [
    "Asset",
    "DuplicateAttempt",
    "Friendship",
    "LedgerEntry",
    "LedgerTransaction",
    "Listing",
    "OwnershipHistory",
    "TransferRequest",
    "User",
    "VerificationCode",
    "Wallet",
]
