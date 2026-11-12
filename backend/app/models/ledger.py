from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class LedgerTransaction(Base):
    """One business event (issuance, transfer, purchase).

    Its entries must sum to zero, so tokens are never created or destroyed by a
    transfer (FR-024). `prev_hash`/`hash` form the tamper-evident hash chain
    (Option B in the blockchain analysis).
    """

    __tablename__ = "ledger_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # issuance | transfer | purchase
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64), unique=True)
    # Who caused the movement: the sender of a transfer, the administrator of an
    # issuance (FR-026). Null for system movements such as the starting balance.
    initiated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)


class LedgerEntry(Base):
    """One side of a transaction: negative amount = debit, positive = credit."""

    __tablename__ = "ledger_entries"
    __table_args__ = (CheckConstraint("amount <> 0", name="ck_entry_nonzero"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    transaction_id: Mapped[int] = mapped_column(ForeignKey("ledger_transactions.id"), index=True)
    wallet_id: Mapped[int] = mapped_column(ForeignKey("wallets.id"), index=True)
    amount: Mapped[int] = mapped_column(BigInteger)
