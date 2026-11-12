"""FriendService: friend requests and the friends list (Friends page)."""

from datetime import datetime, timezone

from sqlalchemy import case, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.friendship import Friendship
from app.models.user import User
from app.services import asset_service


class FriendError(ValueError):
    pass


class UserNotFound(LookupError):
    pass


class FriendshipNotFound(LookupError):
    pass


def _between(a: int, b: int):
    return or_(
        (Friendship.requester_id == a) & (Friendship.addressee_id == b),
        (Friendship.requester_id == b) & (Friendship.addressee_id == a),
    )


def friend_ids(db: Session, user_id: int) -> list[int]:
    rows = db.execute(
        select(Friendship.requester_id, Friendship.addressee_id).where(
            Friendship.status == "accepted",
            or_(Friendship.requester_id == user_id, Friendship.addressee_id == user_id),
        )
    ).all()
    return [r.addressee_id if r.requester_id == user_id else r.requester_id for r in rows]


def overview(db: Session, user_id: int) -> dict:
    """Friends, incoming requests and outgoing requests, each with collection counts."""
    rows = db.execute(
        select(Friendship, User)
        .join(
            User,
            # the other person in the pair
            User.id
            == case(
                (Friendship.requester_id == user_id, Friendship.addressee_id),
                else_=Friendship.requester_id,
            ),
        )
        .where(or_(Friendship.requester_id == user_id, Friendship.addressee_id == user_id))
        .order_by(User.nickname)
    ).all()
    counts = asset_service.counts_for(db, [u.id for _, u in rows])

    result = {"friends": [], "incoming": [], "outgoing": []}
    for f, other in rows:
        item = {
            "id": f.id,
            "user": {"id": other.id, "nickname": other.nickname, **counts.get(other.id, {})},
            "since": f.accepted_at or f.created_at,
        }
        if f.status == "accepted":
            result["friends"].append(item)
        elif f.addressee_id == user_id:
            result["incoming"].append(item)
        else:
            result["outgoing"].append(item)
    return result


def request(db: Session, user_id: int, nickname: str) -> Friendship:
    """Send a request. If they already asked you, this accepts theirs instead."""
    try:
        other = db.scalar(select(User).where(User.nickname == nickname, User.status == "active"))
        if other is None:
            raise UserNotFound(nickname)
        if other.id == user_id:
            raise FriendError("You can't befriend yourself. We tried; it's sad.")
        existing = db.scalar(select(Friendship).where(_between(user_id, other.id)).with_for_update())
        if existing is not None:
            if existing.status == "accepted":
                raise FriendError(f"You and @{other.nickname} are already friends")
            if existing.requester_id == user_id:
                raise FriendError(f"Request to @{other.nickname} is already pending")
            existing.status = "accepted"
            existing.accepted_at = datetime.now(timezone.utc)
            db.commit()
            return existing
        friendship = Friendship(requester_id=user_id, addressee_id=other.id, status="pending")
        db.add(friendship)
        db.commit()
        return friendship
    except IntegrityError:
        db.rollback()  # the same pair was created concurrently
        raise FriendError("A request between you two already exists") from None
    except Exception:
        db.rollback()
        raise


def accept(db: Session, user_id: int, friendship_id: int) -> Friendship:
    try:
        f = db.scalar(select(Friendship).where(Friendship.id == friendship_id).with_for_update())
        if f is None or f.addressee_id != user_id or f.status != "pending":
            raise FriendshipNotFound(friendship_id)
        f.status = "accepted"
        f.accepted_at = datetime.now(timezone.utc)
        db.commit()
        return f
    except Exception:
        db.rollback()
        raise


def remove(db: Session, user_id: int, friendship_id: int) -> None:
    """Decline, cancel or unfriend: either side may remove the row."""
    try:
        f = db.get(Friendship, friendship_id)
        if f is None or user_id not in (f.requester_id, f.addressee_id):
            raise FriendshipNotFound(friendship_id)
        db.delete(f)
        db.commit()
    except Exception:
        db.rollback()
        raise
