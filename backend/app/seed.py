"""Demo data for local development and presentations. Run: python -m app.seed

Creates a handful of verified users with wallets, registers the sample artworks
in frontend/public/art as real assets, lists some for sale, makes a few
friendships and runs one purchase, so every page has something to show.

Everything goes through the real services (ledger, hashing, atomic purchase),
so the data is exactly what the app itself would produce. Safe to run twice:
existing users, assets and listings are left alone.

Every demo account's password is DEMO_PASSWORD. Logging in still needs the
second factor: with no SMTP configured, the code is printed in the backend log.
"""

from pathlib import Path

from sqlalchemy import select

import app.models  # noqa: F401  (registers the tables)
from app.core.config import settings
from app.core.db import Base, SessionLocal, engine
from app.models import Asset, Listing, User, Wallet
from app.services import asset_service, auth_service, friend_service, market_service, wallet_service

DEMO_PASSWORD = "nrt-demo-2026"
ART_DIR = Path(__file__).resolve().parents[2] / "frontend" / "public" / "art"

USERS = [
    # nickname, role
    ("demo", "user"),
    ("aruzhan", "user"),
    ("dias_draws", "user"),
    ("madi_k", "user"),
    ("aigerim", "user"),
    ("timur_px", "user"),
    ("nrt_admin", "admin"),
]

ART = [
    # file, creator, title, description, price (None = not listed)
    ("art-1.jpg", "aruzhan", "After the Rain", "Wet asphalt and one stubborn streetlight. Shot on the walk home from the library.", 40),
    ("art-2.jpg", "dias_draws", "Pink Hour", "The ten minutes when the whole campus turns pink and everybody pretends not to take a photo.", 65),
    ("art-3.jpg", "madi_k", "Two Lilies", "Watercolour study. The second lily was an accident. Now it's the point.", 25),
    ("art-4.jpg", "aigerim", "Morning Swim", "Cold water, warm light. No filter, mostly because I forgot.", 90),
    ("art-5.jpg", "aruzhan", "Green Hill", "A hill. It is green. Sometimes art is honest.", None),
    ("art-6.jpg", "timur_px", "Portrait No. 3", "The third in a series nobody asked for. Numbers one and two are not for sale either.", 120),
]

FRIENDS = [("demo", "aruzhan"), ("demo", "dias_draws"), ("demo", "timur_px"), ("aigerim", "aruzhan")]
PENDING = [("madi_k", "demo")]  # shows up as an incoming request for "demo"


def ensure_user(db, nickname: str, role: str) -> User:
    user = db.scalar(select(User).where(User.nickname == nickname))
    if user is not None:
        return user
    user = User(
        email=f"{nickname}@{settings.allowed_email_domain}",
        nickname=nickname,
        password_hash=auth_service.hash_password(DEMO_PASSWORD),
        role=role,
        status="active",
    )
    db.add(user)
    db.flush()
    db.add(Wallet(user_id=user.id, kind="user", balance=0))
    db.flush()
    # Same path as email verification: the starting balance is a ledger issuance.
    wallet_service.mint(db, user.id, settings.starting_balance)
    db.commit()
    print(f"  user  @{nickname:<11} {user.email}")
    return user


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        print("Users")
        users = {nick: ensure_user(db, nick, role) for nick, role in USERS}

        print("Assets")
        for file, creator, title, description, price in ART:
            path = ART_DIR / file
            if not path.is_file():
                print(f"  skip  {file} (not found)")
                continue
            data = path.read_bytes()
            existing = db.scalar(select(Asset).where(Asset.sha256 == asset_service.compute_image_hash(data)))
            asset = existing or asset_service.register_asset(db, users[creator].id, data, title, description)
            print(f"  {'have ' if existing else 'added'} “{title}” by @{creator}")
            if price and asset.owner_id == users[creator].id:
                listed = db.scalar(select(Listing.id).where(Listing.asset_id == asset.id, Listing.status == "active"))
                if listed is None:
                    market_service.create_listing(db, users[creator].id, asset.id, price)

        print("Friends")
        for a, b in FRIENDS:
            for requester, addressee in ((a, b), (b, a)):  # second call accepts the first
                try:
                    friend_service.request(db, users[requester].id, addressee)
                except friend_service.FriendError:
                    pass
        for a, b in PENDING:
            try:
                friend_service.request(db, users[a].id, b)
            except friend_service.FriendError:
                pass

        # One sale, so ownership history and the ledger show a purchase.
        lilies = db.scalar(select(Asset).where(Asset.title == "Two Lilies"))
        if lilies is not None and lilies.owner_id == users["madi_k"].id:
            listing = db.scalar(select(Listing).where(Listing.asset_id == lilies.id, Listing.status == "active"))
            if listing is not None:
                market_service.purchase(db, users["timur_px"].id, listing.id, listing.price)
                print("Purchase\n  @timur_px bought “Two Lilies” from @madi_k")

    print(f"\nDone. Log in as demo@{settings.allowed_email_domain} / {DEMO_PASSWORD}")
    print("The 6-digit login code appears in the backend log (no SMTP configured).")


if __name__ == "__main__":
    main()
