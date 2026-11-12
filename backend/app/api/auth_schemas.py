"""JSON contracts used by the authentication frontend and OpenAPI docs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AuthRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(min_length=3, max_length=255)


class RegisterRequest(AuthRequest):
    nickname: str = Field(pattern=r"^[A-Za-z0-9_]{3,50}$")
    password: str = Field(min_length=8, max_length=72)


class LoginRequest(AuthRequest):
    password: str = Field(min_length=1, max_length=72)


class CodeRequest(AuthRequest):
    code: str = Field(pattern=r"^[0-9]{6}$")


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    email: str
    nickname: str
    role: Literal["user", "admin", "moderator"]
    status: str


class NextStepResponse(BaseModel):
    next_step: Literal["verify_email", "mfa"]
    message: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class AuthConfigResponse(BaseModel):
    allowed_email_domain: str
    starting_balance: int
    verification_code_ttl_minutes: int
