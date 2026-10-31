from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Wallet(Base):
    """A ledger account.

    `kind = 'user'` wallets belong to people and can never go negative (FR-021).
    One `kind = 'issuance'` system wallet is the source of all new tokens: in
    double-entry, issuing 100 tokens is -100 on issuance and +100 on the user,
    so its balance is minus the total supply in circulation (FR-065).
    """

    __tablename__ = "wallets"
    __table_args__ = (
        CheckConstraint("kind = 'issuance' OR balance >= 0", name="ck_wallet_non_negative"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="user")
    balance: Mapped[int] = mapped_column(BigInteger, default=0)
