from fastapi import APIRouter

from app.api.errors import not_implemented

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register")
def register():
    raise not_implemented("UC-01 register")


@router.post("/verify")
def verify():
    raise not_implemented("UC-01 verify email")


@router.post("/login")
def login():
    raise not_implemented("UC-02 password step")


@router.post("/mfa")
def mfa():
    raise not_implemented("UC-02 second factor")
