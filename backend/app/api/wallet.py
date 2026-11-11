from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.wallet_schemas import (
    BalanceResponse,
    HistoryResponse,
    LedgerRecord,
    TransferConfirmRequest,
    TransferPreviewRequest,
    TransferPreviewResponse,
)
from app.core.db import get_db
from app.models.user import User
from app.services import ledger_service, wallet_service

# Every wallet route needs an authenticated, active user.
router = APIRouter(tags=["wallet"], dependencies=[Depends(get_current_user)])


def wallet_http_error(exc: Exception) -> HTTPException:
    """Translate WalletService errors into HTTP responses (shared with admin issuance)."""
    if isinstance(exc, wallet_service.RecipientNotFound):
        return HTTPException(status_code=404, detail="Recipient not found")
    if isinstance(exc, wallet_service.WalletNotFound):
        return HTTPException(status_code=404, detail="Wallet not found")
    if isinstance(exc, wallet_service.TransferRequestNotFound):
        return HTTPException(status_code=404, detail="Transfer not found; preview it again")
    if isinstance(exc, wallet_service.InvalidTransfer):
        return HTTPException(status_code=400, detail=str(exc))
    if isinstance(exc, wallet_service.InsufficientFunds):
        return HTTPException(status_code=409, detail="Insufficient tokens")  # FR-020
    if isinstance(exc, wallet_service.TransferRequestExpired):
        return HTTPException(status_code=409, detail="Confirmation expired; preview it again")
    if isinstance(exc, wallet_service.TransferAlreadyConfirmed):
        return HTTPException(status_code=409, detail="Transfer already confirmed")
    if isinstance(exc, wallet_service.NotAuthorized):
        return HTTPException(status_code=403, detail="Insufficient permissions")
    raise exc


WALLET_ERRORS = (
    wallet_service.WalletNotFound,
    wallet_service.TransferRequestNotFound,
    wallet_service.InvalidTransfer,
    wallet_service.InsufficientFunds,
    wallet_service.TransferRequestExpired,
    wallet_service.TransferAlreadyConfirmed,
    wallet_service.NotAuthorized,
)


@router.get("/wallet", response_model=BalanceResponse)
def get_wallet(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """UC-03: the signed-in user's current balance (FR-012)."""
    try:
        return {"balance": wallet_service.get_balance(db, user.id)}
    except WALLET_ERRORS as exc:
        raise wallet_http_error(exc) from None


@router.get("/wallet/history", response_model=HistoryResponse)
def get_history(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """UC-03: the signed-in user's token movements, newest first (FR-013)."""
    try:
        items, total = wallet_service.get_history(db, user.id, limit, offset)
    except WALLET_ERRORS as exc:
        raise wallet_http_error(exc) from None
    return {"items": items, "total": total, "limit": limit, "offset": offset}


@router.post("/transfers/preview", response_model=TransferPreviewResponse)
def preview_transfer(
    body: TransferPreviewRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """UC-04 step 1: show the transfer details. No tokens move yet (FR-019)."""
    try:
        request, recipient, balance = wallet_service.preview_transfer(
            db, user.id, body.recipient, body.amount
        )
    except WALLET_ERRORS as exc:
        raise wallet_http_error(exc) from None
    return {
        "transfer_id": request.id,
        "recipient": {"id": recipient.id, "nickname": recipient.nickname},
        "amount": request.amount,
        "balance": balance,
        "balance_after": balance - request.amount,
        "expires_at": request.expires_at,
    }


@router.post("/transfers/confirm", response_model=LedgerRecord)
def confirm_transfer(
    body: TransferConfirmRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """UC-04 step 2: the sender confirms and the transfer is committed atomically."""
    try:
        tx = wallet_service.confirm_transfer(db, user.id, body.transfer_id)
    except WALLET_ERRORS as exc:
        raise wallet_http_error(exc) from None
    return ledger_service.describe_transactions(db, [tx.id])[tx.id]
