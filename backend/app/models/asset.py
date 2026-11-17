from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text, event, func, inspect
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class PermanentFieldChanged(ValueError):
    """An attempt to rewrite part of an asset's permanent record (FR-036)."""


class Asset(Base):
    __tablename__ = "assets"

    # Fixed at registration and never updated: the fingerprint, the stored file
    # it names, and who created the asset. active_history keeps the old value
    # even when it was not loaded, so a change is always detected before the
    # UPDATE is sent. (owner_id is not here: it changes on every sale.)
    PERMANENT_FIELDS = ("sha256", "storage_key", "creator_id")

    id: Mapped[int] = mapped_column(primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), unique=True, active_history=True)  # FR-031..036
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    storage_key: Mapped[str] = mapped_column(String(255), active_history=True)
    # The uploading user (FR-037); stays the creator after any number of sales.
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"), active_history=True)
    # A single NOT NULL column means exactly one current owner (FR-039).
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


@event.listens_for(Asset, "before_update")
def _keep_permanent_fields(mapper, connection, asset: Asset) -> None:
    """FR-036, FR-037: the image hash and the creator are part of the asset's
    permanent record.

    Guards ORM updates (the only way the app changes assets). A raw SQL or bulk
    UPDATE bypasses it; a database trigger would cover that once migrations exist.
    """
    state = inspect(asset)
    for field in Asset.PERMANENT_FIELDS:
        if state.attrs[field].history.has_changes():
            raise PermanentFieldChanged(f"Asset.{field} is permanent and cannot be changed")


class OwnershipHistory(Base):
    """Append-only provenance log (FR-041, FR-042, FR-061)."""

    __tablename__ = "ownership_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    asset_id: Mapped[int] = mapped_column(ForeignKey("assets.id"), index=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    acquired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Null for the initial registration, set for purchases.
    ledger_transaction_id: Mapped[int | None] = mapped_column(ForeignKey("ledger_transactions.id"))


class OwnershipHistoryIsAppendOnly(ValueError):
    """An attempt to edit or delete a past ownership record (FR-041)."""


@event.listens_for(OwnershipHistory, "before_update")
@event.listens_for(OwnershipHistory, "before_delete")
def _keep_ownership_history(mapper, connection, record: OwnershipHistory) -> None:
    """FR-041: previous ownership records are preserved after ownership changes.

    An ownership change only ever adds a row; existing rows are never edited or
    removed. Same scope as _keep_permanent_fields: guards the ORM, not raw SQL.
    """
    raise OwnershipHistoryIsAppendOnly("Ownership history is append-only")


class DuplicateAttempt(Base):
    """Rejected upload whose hash already exists (FR-034, FR-068)."""

    __tablename__ = "duplicate_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
