"""WalletService: balances and token transfers (UC-03, UC-04, UC-05)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ledger import LedgerTransaction
from app.models.wallet import Wallet
from app.services import ledger_service


class WalletNotFound(LookupError):
    """The user has no wallet (not activated yet, or no such user)."""


class InvalidTransfer(ValueError):
    """Non-positive amount, or sending to yourself."""


class InsufficientFunds(Exception):
    """The sender's balance is lower than the amount (FR-020)."""


def get_balance(db: Session, user_id: int) -> int:
    """Current token balance of a user's wallet (FR-012)."""
    balance = db.scalar(select(Wallet.balance).where(Wallet.user_id == user_id))
    if balance is None:
        raise WalletNotFound(user_id)
    return balance


def transfer(db: Session, sender_id: int, receiver_id: int, amount: int) -> LedgerTransaction:
    """Atomic user-to-user transfer. Follows the UC-04 sequence diagram.

    Either both balances change and the ledger records it, or nothing changes
    (FR-022, FR-023).
    """
    if amount <= 0:
        raise InvalidTransfer("amount must be positive")
    if sender_id == receiver_id:
        raise InvalidTransfer("cannot transfer to yourself")

    try:
        # lockWallets(): a concurrent transfer touching either wallet waits here
        # until we commit. Locking in id order means two opposite transfers
        # (A->B and B->A) take the locks in the same order and cannot deadlock.
        wallets = db.scalars(
            select(Wallet)
            .where(Wallet.user_id.in_([sender_id, receiver_id]))
            .order_by(Wallet.id)
            .with_for_update()
        ).all()
        by_user = {w.user_id: w for w in wallets}
        if sender_id not in by_user:
            raise WalletNotFound(sender_id)
        if receiver_id not in by_user:
            raise WalletNotFound(receiver_id)
        sender, receiver = by_user[sender_id], by_user[receiver_id]

        # The balance is read *after* the lock, so no one can spend it meanwhile.
        if sender.balance < amount:
            raise InsufficientFunds(f"balance {sender.balance} < {amount}")

        # debitAndCredit()
        sender.balance -= amount
        receiver.balance += amount

        # recordTransfer(): same transaction as the balance update.
        tx = ledger_service.record_transaction(
            db, "transfer", [(sender.id, -amount), (receiver.id, amount)]
        )
        db.commit()
        return tx
    except Exception:
        db.rollback()  # FR-023: no partial transfer, locks released
        raise


def issue(db, admin_id: int, user_id: int, amount: int):
    """Admin-only issuance (FR-025, FR-026): issuance wallet -amount, user +amount."""
    raise NotImplementedError
