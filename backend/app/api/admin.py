from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import require_admin
from app.api.errors import not_implemented
from app.api.wallet import WALLET_ERRORS, wallet_http_error
from app.api.wallet_schemas import IssueRequest, LedgerRecord
from app.core.db import get_db
from app.models.user import User
from app.services import ledger_service, wallet_service

# require_admin on the router: Regular Users and moderators get 403 on every
# route here, including issuance (FR-009, FR-027).
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def economy_stats():
    raise not_implemented("UC-13 monitor economy")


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
