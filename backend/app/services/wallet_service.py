"""WalletService: balances and token transfers (UC-03, UC-04, UC-05)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ledger import LedgerTransaction
from app.models.user import User
from app.models.wallet import Wallet
from app.services import ledger_service


class WalletNotFound(LookupError):
    """The user has no wallet (not activated yet, or no such user)."""


class InvalidTransfer(ValueError):
    """Non-positive amount, or sending to yourself."""


class InsufficientFunds(Exception):
    """The sender's balance is lower than the amount (FR-020)."""


class NotAuthorized(PermissionError):
    """The acting user lacks the role required for this operation."""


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
            .execution_options(populate_existing=True)  # fresh values, not cached ones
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


def mint(db: Session, user_id: int, amount: int) -> LedgerTransaction:
    """Bring new tokens into circulation: issuance wallet -amount, user +amount.

    The only way tokens are ever created (FR-024). Does NOT commit: used both by
    `issue` (UC-05) and by account activation (UC-01, starting balance), where
    it must share one transaction with activating the user.
    """
    if amount <= 0:
        raise InvalidTransfer("amount must be positive")

    # The single system wallet; created on first use. Its balance is minus the
    # total supply, so the CHECK constraint lets it (and only it) go negative.
    if db.scalar(select(Wallet.id).where(Wallet.kind == "issuance")) is None:
        db.add(Wallet(kind="issuance", user_id=None, balance=0))
        db.flush()

    # Same locking rule as transfer: both rows, in id order.
    wallets = db.scalars(
        select(Wallet)
        .where((Wallet.user_id == user_id) | (Wallet.kind == "issuance"))
        .order_by(Wallet.id)
        .with_for_update()
        .execution_options(populate_existing=True)  # fresh values, not cached ones
    ).all()
    issuance = next(w for w in wallets if w.kind == "issuance")
    target = next((w for w in wallets if w.user_id == user_id), None)
    if target is None:
        raise WalletNotFound(user_id)

    issuance.balance -= amount
    target.balance += amount
    return ledger_service.record_transaction(
        db, "issuance", [(issuance.id, -amount), (target.id, amount)]
    )


def issue(db: Session, admin_id: int, user_id: int, amount: int) -> LedgerTransaction:
    """Admin-only issuance (UC-05, FR-025..027)."""
    try:
        # Checked here as well as in the API: the service must be safe on its own.
        admin = db.get(User, admin_id)
        if admin is None or admin.role != "admin":
            raise NotAuthorized("only administrators can issue tokens")

        tx = mint(db, user_id, amount)
        db.commit()
        return tx
    except Exception:
        db.rollback()
        raise
