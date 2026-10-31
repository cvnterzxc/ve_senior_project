from fastapi import APIRouter

from app.api.errors import not_implemented

router = APIRouter(tags=["wallet"])


@router.get("/wallet")
def get_wallet():
    raise not_implemented("UC-03 balance")


@router.get("/wallet/history")
def get_history():
    raise not_implemented("UC-03 transaction history")


@router.post("/transfers/preview")
def preview_transfer():
    raise not_implemented("UC-04 preview")


@router.post("/transfers/confirm")
def confirm_transfer():
    raise not_implemented("UC-04 confirm")
