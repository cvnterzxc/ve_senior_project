"""WalletService: balances and token transfers (UC-03, UC-04, UC-05)."""

from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.ledger import LedgerEntry, LedgerTransaction
from app.models.transfer import TransferRequest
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


class RecipientNotFound(WalletNotFound):
    """No active user with that nickname."""


class TransferRequestNotFound(LookupError):
    """No such previewed transfer for this user."""


class TransferRequestExpired(Exception):
    """The preview was not confirmed in time; start the transfer again."""


class TransferAlreadyConfirmed(Exception):
    """The previewed transfer has already been confirmed and executed."""


def get_balance(db: Session, user_id: int) -> int:
    """Current token balance of a user's wallet (FR-012)."""
    balance = db.scalar(select(Wallet.balance).where(Wallet.user_id == user_id))
    if balance is None:
        raise WalletNotFound(user_id)
    return balance


def get_history(
    db: Session, user_id: int, limit: int = 50, offset: int = 0
) -> tuple[list[dict], int]:
    """The user's token movements, newest first, and their total count (FR-013).

    Each item is a ledger record (see `ledger_service.describe_transactions`)
    plus `direction` ("in"/"out") and `delta`, the signed change to this
    user's balance. Read-only: nothing is changed (UC-03).
    """
    wallet_id = db.scalar(select(Wallet.id).where(Wallet.user_id == user_id))
    if wallet_id is None:
        raise WalletNotFound(user_id)

    total = db.scalar(
        select(func.count()).select_from(LedgerEntry).where(LedgerEntry.wallet_id == wallet_id)
    )
    mine = db.execute(
        select(LedgerEntry.transaction_id, LedgerEntry.amount)
        .where(LedgerEntry.wallet_id == wallet_id)
        .order_by(LedgerEntry.transaction_id.desc(), LedgerEntry.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    records = ledger_service.describe_transactions(db, [row.transaction_id for row in mine])
    items = [
        {
            **records[row.transaction_id],
            "direction": "in" if row.amount > 0 else "out",
            "delta": row.amount,
        }
        for row in mine
    ]
    return items, total


def _move(
    db: Session, sender_id: int, receiver_id: int, amount: int, kind: str = "transfer"
) -> LedgerTransaction:
    """Debit, credit and ledger record of a transfer. Does NOT commit or roll back:
    the caller owns the transaction, so it can include other changes in it (the
    marketplace uses it with kind="purchase" next to the ownership change)."""
    if amount <= 0:
        raise InvalidTransfer("amount must be positive")
    if sender_id == receiver_id:
        raise InvalidTransfer("cannot transfer to yourself")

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
    return ledger_service.record_transaction(
        db,
        kind,
        [(sender.id, -amount), (receiver.id, amount)],
        initiated_by=sender_id,
    )


def transfer(db: Session, sender_id: int, receiver_id: int, amount: int) -> LedgerTransaction:
    """Atomic user-to-user transfer. Follows the UC-04 sequence diagram.

    Either both balances change and the ledger records it, or nothing changes
    (FR-022, FR-023). The HTTP API does not call this directly: it goes through
    `preview_transfer` + `confirm_transfer`, so the user confirms first (FR-019).
    """
    try:
        tx = _move(db, sender_id, receiver_id, amount)
        db.commit()
        return tx
    except Exception:
        db.rollback()  # FR-023: no partial transfer, locks released
        raise


def preview_transfer(
    db: Session, sender_id: int, recipient_nickname: str, amount: int
) -> tuple[TransferRequest, User, int]:
    """UC-04 step 1: validate a transfer and store it as pending. Moves no tokens.

    Returns the pending request, the recipient and the sender's current balance,
    which the interface shows before asking for confirmation (FR-019).
    """
    if amount <= 0:
        raise InvalidTransfer("amount must be positive")
    try:
        receiver = db.scalar(
            select(User).where(User.nickname == recipient_nickname, User.status == "active")
        )
        if receiver is None:
            raise RecipientNotFound(recipient_nickname)
        if receiver.id == sender_id:
            raise InvalidTransfer("cannot transfer to yourself")

        # Early answer only; the binding check is repeated under lock on confirm.
        balance = get_balance(db, sender_id)
        if balance < amount:
            raise InsufficientFunds(f"balance {balance} < {amount}")

        request = TransferRequest(
            sender_id=sender_id,
            receiver_id=receiver.id,
            amount=amount,
            status="pending",
            expires_at=datetime.now(timezone.utc)
            + timedelta(minutes=settings.transfer_confirmation_ttl_minutes),
        )
        db.add(request)
        db.commit()
        return request, receiver, balance
    except Exception:
        db.rollback()
        raise


def confirm_transfer(db: Session, sender_id: int, request_id: int) -> LedgerTransaction:
    """UC-04 step 2: the sender confirms a previewed transfer and it is committed.

    Marking the request confirmed, the debit, the credit and the ledger record
    are one database transaction (FR-022): any failure rolls all of it back and
    the request stays pending (FR-023).
    """
    try:
        # Lock the request: a double-clicked "confirm" waits here, then sees
        # "confirmed" and is rejected instead of sending the tokens twice.
        request = db.scalar(
            select(TransferRequest)
            .where(TransferRequest.id == request_id, TransferRequest.sender_id == sender_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if request is None:  # also when it belongs to someone else
            raise TransferRequestNotFound(request_id)
        if request.status != "pending":
            raise TransferAlreadyConfirmed(request_id)
        now = datetime.now(timezone.utc)
        if request.expires_at <= now:
            raise TransferRequestExpired(request_id)

        tx = _move(db, request.sender_id, request.receiver_id, request.amount)
        request.status = "confirmed"
        request.confirmed_at = now
        request.ledger_transaction_id = tx.id
        db.commit()
        return tx
    except Exception:
        db.rollback()
        raise


def mint(
    db: Session, user_id: int, amount: int, initiated_by: int | None = None
) -> LedgerTransaction:
    """Bring new tokens into circulation: issuance wallet -amount, user +amount.

    The only way tokens are ever created (FR-024). Does NOT commit: used both by
    `issue` (UC-05) and by account activation (UC-01, starting balance), where
    it must share one transaction with activating the user. `initiated_by` is
    the administrator behind the issuance, or None for the starting balance.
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
        db,
        "issuance",
        [(issuance.id, -amount), (target.id, amount)],
        initiated_by=initiated_by,
    )


def issue(db: Session, admin_id: int, user_id: int, amount: int) -> LedgerTransaction:
    """Admin-only issuance (UC-05, FR-025..027)."""
    try:
        # Checked here as well as in the API: the service must be safe on its own.
        admin = db.get(User, admin_id)
        if admin is None or admin.role != "admin":
            raise NotAuthorized("only administrators can issue tokens")

        # The ledger record names the administrator, so every issuance can be
        # traced to the person who authorised it (FR-026).
        tx = mint(db, user_id, amount, initiated_by=admin_id)
        db.commit()
        return tx
    except Exception:
        db.rollback()
        raise
