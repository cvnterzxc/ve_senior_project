import pytest
from sqlalchemy import func, select

from app.models import LedgerEntry, LedgerTransaction, User, Wallet
from app.services.ledger_service import verify_chain
from app.services.wallet_service import (
    InsufficientFunds,
    InvalidTransfer,
    WalletNotFound,
    get_balance,
    transfer,
)


@pytest.fixture
def users(db):
    """Alice with 100 tokens, Bob with 0, Carol without a wallet."""
    alice = User(email="alice@university.edu", nickname="alice", password_hash="x", status="active")
    bob = User(email="bob@university.edu", nickname="bob", password_hash="x", status="active")
    carol = User(email="carol@university.edu", nickname="carol", password_hash="x")
    db.add_all([alice, bob, carol])
    db.flush()
    db.add_all([Wallet(user_id=alice.id, balance=100), Wallet(user_id=bob.id, balance=0)])
    db.commit()  # setup is "already in the database" before the service runs
    return alice, bob, carol


def ledger_size(db) -> int:
    return db.scalar(select(func.count()).select_from(LedgerTransaction))


def test_get_balance(db, users):
    alice, bob, carol = users
    assert get_balance(db, alice.id) == 100
    assert get_balance(db, bob.id) == 0
    with pytest.raises(WalletNotFound):
        get_balance(db, carol.id)


def test_transfer_moves_tokens_and_records_ledger(db, users):
    alice, bob, _ = users

    tx = transfer(db, alice.id, bob.id, 30)

    assert get_balance(db, alice.id) == 70
    assert get_balance(db, bob.id) == 30
    amounts = db.scalars(select(LedgerEntry.amount).where(LedgerEntry.transaction_id == tx.id)).all()
    assert sorted(amounts) == [-30, 30]
    assert tx.kind == "transfer"
    assert verify_chain(db)


def test_whole_balance_can_be_sent(db, users):
    alice, bob, _ = users
    transfer(db, alice.id, bob.id, 100)
    assert get_balance(db, alice.id) == 0


@pytest.mark.parametrize(
    ("amount", "error"),
    [
        (101, InsufficientFunds),  # FR-020: more than Alice has
        (0, InvalidTransfer),
        (-5, InvalidTransfer),  # would pull tokens from Bob
    ],
)
def test_rejected_transfer_changes_nothing(db, users, amount, error):
    alice, bob, _ = users
    before = ledger_size(db)

    with pytest.raises(error):
        transfer(db, alice.id, bob.id, amount)

    # FR-023: balances and ledger are exactly as before.
    assert get_balance(db, alice.id) == 100
    assert get_balance(db, bob.id) == 0
    assert ledger_size(db) == before


def test_cannot_transfer_to_yourself(db, users):
    alice, _, _ = users
    with pytest.raises(InvalidTransfer):
        transfer(db, alice.id, alice.id, 10)


def test_cannot_transfer_to_user_without_wallet(db, users):
    alice, _, carol = users
    with pytest.raises(WalletNotFound):
        transfer(db, alice.id, carol.id, 10)
    assert get_balance(db, alice.id) == 100


def test_total_supply_is_preserved(db, users):
    """FR-024: transfers only move tokens around."""
    alice, bob, _ = users
    total = lambda: db.scalar(select(func.sum(Wallet.balance)).where(Wallet.user_id.in_([alice.id, bob.id])))

    transfer(db, alice.id, bob.id, 40)
    transfer(db, bob.id, alice.id, 15)

    assert total() == 100
