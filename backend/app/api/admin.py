from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin
from app.api.wallet import WALLET_ERRORS, wallet_http_error
from app.api.wallet_schemas import IssueRequest, LedgerRecord
from app.core.db import get_db
from app.models import DuplicateAttempt, LedgerTransaction, Listing, User, Wallet
from app.services import ledger_service, wallet_service

# require_admin on the router: Regular Users and moderators get 403 on every
# route here, including issuance (FR-009, FR-027).
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def economy_stats(db: Session = Depends(get_db)):
    """UC-13: read-only view of the economy (FR-065 .. FR-068). Changes nothing."""
    # Double-entry: the issuance wallet holds minus everything ever issued.
    issuance = db.scalar(select(Wallet.balance).where(Wallet.kind == "issuance")) or 0
    held = db.scalar(select(func.coalesce(func.sum(Wallet.balance), 0)).where(Wallet.kind == "user"))
    by_kind = dict(
        db.execute(select(LedgerTransaction.kind, func.count()).group_by(LedgerTransaction.kind)).all()
    )
    recent_ids = db.scalars(select(LedgerTransaction.id).order_by(LedgerTransaction.id.desc()).limit(15)).all()
    recent = ledger_service.describe_transactions(db, list(recent_ids))
    active = db.execute(
        select(func.count(), func.coalesce(func.sum(Listing.price), 0)).where(Listing.status == "active")
    ).one()
    duplicates = db.execute(
        select(DuplicateAttempt.id, DuplicateAttempt.sha256, DuplicateAttempt.attempted_at, User.nickname)
        .join(User, User.id == DuplicateAttempt.user_id)
        .order_by(DuplicateAttempt.id.desc())
        .limit(15)
    ).all()
    return {
        "circulation": -issuance,  # FR-065
        "held_by_users": held,  # equals circulation unless the ledger is broken
        "users": db.scalar(select(func.count()).select_from(User).where(User.status == "active")),
        "transactions": by_kind,  # FR-066
        "recent_transactions": [recent[i] for i in recent_ids],
        "active_listings": {"count": active[0], "total_price": active[1]},  # FR-067
        "duplicate_attempts": {  # FR-068
            "count": db.scalar(select(func.count()).select_from(DuplicateAttempt)),
            "recent": [
                {"id": d.id, "sha256": d.sha256, "attempted_at": d.attempted_at, "nickname": d.nickname}
                for d in duplicates
            ],
        },
        "chain_valid": ledger_service.verify_chain(db),
    }


@router.post("/issue", response_model=LedgerRecord, status_code=201)
def issue_tokens(
    body: IssueRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """UC-05: an administrator issues new tokens to a user's wallet (FR-025, FR-026)."""
    try:
        recipient_id = db.scalar(
            select(User.id).where(User.nickname == body.recipient, User.status == "active")
        )
        if recipient_id is None:
            raise wallet_service.RecipientNotFound(body.recipient)
        tx = wallet_service.issue(db, admin.id, recipient_id, body.amount)
    except WALLET_ERRORS as exc:
        raise wallet_http_error(exc) from None
    return ledger_service.describe_transactions(db, [tx.id])[tx.id]
