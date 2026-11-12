"""Friends and public profiles (Friends page, other people's collections)."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.api.wallet_schemas import Nickname
from app.core.db import get_db
from app.models.user import User
from app.services import asset_service, friend_service

router = APIRouter(tags=["friends"], dependencies=[Depends(get_current_user)])


class FriendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    nickname: Nickname


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, friend_service.UserNotFound):
        return HTTPException(status_code=404, detail="No user with that nickname")
    if isinstance(exc, friend_service.FriendshipNotFound):
        return HTTPException(status_code=404, detail="Request not found")
    if isinstance(exc, friend_service.FriendError):
        return HTTPException(status_code=409, detail=str(exc))
    raise exc


ERRORS = (friend_service.UserNotFound, friend_service.FriendshipNotFound, friend_service.FriendError)


@router.get("/friends")
def list_friends(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return friend_service.overview(db, user.id)


@router.post("/friends", status_code=201)
def add_friend(body: FriendRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        f = friend_service.request(db, user.id, body.nickname)
    except ERRORS as exc:
        raise _error(exc) from None
    return {"id": f.id, "status": f.status}


@router.post("/friends/{friendship_id}/accept")
def accept_friend(friendship_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        f = friend_service.accept(db, user.id, friendship_id)
    except ERRORS as exc:
        raise _error(exc) from None
    return {"id": f.id, "status": f.status}


@router.delete("/friends/{friendship_id}", status_code=204)
def remove_friend(friendship_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        friend_service.remove(db, user.id, friendship_id)
    except ERRORS as exc:
        raise _error(exc) from None


@router.get("/users/{nickname}")
def profile(nickname: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """A user's public profile: nickname, join date and current collection."""
    other = db.scalar(select(User).where(User.nickname == nickname, User.status == "active"))
    if other is None:
        raise HTTPException(status_code=404, detail="No user with that nickname")
    return {
        "id": other.id,
        "nickname": other.nickname,
        "joined_at": other.created_at,
        "is_friend": other.id in friend_service.friend_ids(db, user.id),
        "assets": asset_service.owned_by(db, other.id),
        **asset_service.counts_for(db, [other.id])[other.id],
    }
