from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.auth_schemas import (
    AuthConfigResponse,
    CodeRequest,
    LoginRequest,
    NextStepResponse,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.api.dependencies import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.models.user import User
from app.services import auth_service, email_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/config", response_model=AuthConfigResponse)
def auth_config():
    """Public registration rules used by the frontend. Never expose secrets."""
    return {
        "allowed_email_domain": settings.allowed_email_domain,
        "starting_balance": settings.starting_balance,
        "verification_code_ttl_minutes": settings.verification_code_ttl_minutes,
    }


@router.post("/register", response_model=NextStepResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    try:
        auth_service.register(db, body.email, body.nickname, body.password)
    except auth_service.RegistrationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    except email_service.EmailDeliveryError:
        raise HTTPException(status_code=503, detail="Email unavailable; retry registration") from None
    return {"next_step": "verify_email", "message": "Verification code sent"}


@router.post("/verify", response_model=UserResponse)
def verify(body: CodeRequest, db: Session = Depends(get_db)):
    try:
        return auth_service.verify_email(db, body.email, body.code)
    except auth_service.InvalidCode as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None


@router.post("/login", response_model=NextStepResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    try:
        auth_service.login(db, body.email, body.password)
    except auth_service.InvalidCredentials as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from None
    except email_service.EmailDeliveryError:
        raise HTTPException(status_code=503, detail="Email unavailable; retry login") from None
    # No access token is returned until the second factor succeeds.
    return {"next_step": "mfa", "message": "Login code sent"}


@router.post("/mfa", response_model=TokenResponse)
def mfa(body: CodeRequest, db: Session = Depends(get_db)):
    try:
        token = auth_service.verify_login(db, body.email, body.code)
    except auth_service.InvalidCode as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from None
    return {"access_token": token, "expires_in": settings.access_token_ttl_minutes * 60}


@router.get("/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)):
    return user
