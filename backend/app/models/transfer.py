from datetime import datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class TransferRequest(Base):
    """A transfer the sender has previewed but not yet confirmed (FR-019, UC-04).

    Previewing creates a `pending` row and moves no tokens. Confirming it runs
    the transfer and marks the row `confirmed` in the same database transaction,
    so one request can never be executed twice (double-click, retry, replay).
    """

    __tablename__ = "transfer_requests"
    __table_args__ = (CheckConstraint("amount > 0", name="ck_transfer_request_amount_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    receiver_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    amount: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | confirmed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set on confirmation: links the request to the ledger record it produced.
    ledger_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_transactions.id"))
