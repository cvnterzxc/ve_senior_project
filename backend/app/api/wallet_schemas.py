"""JSON contracts for the wallet, transfer and issuance endpoints."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# Far above any realistic balance, and safely inside a PostgreSQL BIGINT.
MAX_AMOUNT = 1_000_000_000_000

Nickname = Annotated[str, Field(pattern=r"^[A-Za-z0-9_]{3,50}$")]
Amount = Annotated[int, Field(gt=0, le=MAX_AMOUNT)]


class BalanceResponse(BaseModel):
    balance: int


class Account(BaseModel):
    """One side of a ledger record. The issuance wallet has no user."""

    wallet_id: int
    kind: Literal["user", "issuance"]
    user_id: int | None
    nickname: str | None


class LedgerRecord(BaseModel):
    id: int
    kind: str  # issuance | transfer | purchase
    source: Account  # FR-015
    destination: Account  # FR-016
    amount: int  # FR-017, always positive
    completed_at: datetime  # FR-018
    hash: str
    initiated_by: int | None  # user id; null for system movements


class HistoryItem(LedgerRecord):
    direction: Literal["in", "out"]
    delta: int  # signed change to the viewer's balance


class HistoryResponse(BaseModel):
    items: list[HistoryItem]
    total: int
    limit: int
    offset: int


class TransferPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient: Nickname
    amount: Amount


class Recipient(BaseModel):
    id: int
    nickname: str


class TransferPreviewResponse(BaseModel):
    transfer_id: int  # send this back to /transfers/confirm
    recipient: Recipient
    amount: int
    balance: int
    balance_after: int
    expires_at: datetime


class TransferConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transfer_id: int = Field(gt=0, le=2_147_483_647)


class IssueRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipient: Nickname
    amount: Amount
