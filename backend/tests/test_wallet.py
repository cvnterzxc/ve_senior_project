import pytest
from sqlalchemy import func, select

from app.models import LedgerEntry, LedgerTransaction, User, Wallet
from app.services.ledger_service import verify_chain
from app.services.wallet_service import (
    InsufficientFunds,
    InvalidTransfer,
    NotAuthorized,
    WalletNotFound,
    get_balance,
    get_history,
    issue,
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


@pytest.fixture
def admin(db):
    admin = User(
        email="admin@university.edu", nickname="admin", password_hash="x", role="admin", status="active"
    )
    db.add(admin)
    db.commit()
    return admin


def issuance_balance(db) -> int:
    return db.scalar(select(Wallet.balance).where(Wallet.kind == "issuance"))


def test_admin_issues_tokens(db, users, admin):
    _, bob, _ = users
    before = issuance_balance(db) or 0

    tx = issue(db, admin.id, bob.id, 50)

    assert tx.kind == "issuance"
    assert get_balance(db, bob.id) == 50
    # FR-065: the issuance wallet goes negative by exactly what was issued.
    assert issuance_balance(db) == before - 50
    assert verify_chain(db)


def test_there_is_only_one_issuance_wallet(db, users, admin):
    alice, bob, _ = users
    issue(db, admin.id, alice.id, 10)
    issue(db, admin.id, bob.id, 10)

    count = db.scalar(select(func.count()).select_from(Wallet).where(Wallet.kind == "issuance"))
    assert count == 1


def test_regular_user_cannot_issue(db, users):
    """FR-027."""
    alice, bob, _ = users
    before = ledger_size(db)

    with pytest.raises(NotAuthorized):
        issue(db, alice.id, bob.id, 1_000_000)

    assert get_balance(db, bob.id) == 0
    assert ledger_size(db) == before


@pytest.mark.parametrize("amount", [0, -10])
def test_issue_rejects_non_positive_amount(db, users, admin, amount):
    _, bob, _ = users
    with pytest.raises(InvalidTransfer):
        issue(db, admin.id, bob.id, amount)


def test_cannot_issue_to_user_without_wallet(db, users, admin):
    _, _, carol = users
    with pytest.raises(WalletNotFound):
        issue(db, admin.id, carol.id, 10)


def test_issuing_keeps_the_books_balanced(db, users, admin):
    """Double-entry: issuance adds to a user exactly what it takes from the issuance
    wallet, so the sum over ALL wallets never changes."""
    alice, bob, _ = users
    all_wallets = lambda: db.scalar(select(func.sum(Wallet.balance)))
    before = all_wallets()

    issue(db, admin.id, alice.id, 25)
    transfer(db, alice.id, bob.id, 40)

    assert all_wallets() == before


def test_ledger_records_who_initiated_the_movement(db, users, admin):
    """FR-026: an issuance is traceable to the administrator behind it."""
    alice, bob, _ = users
    assert issue(db, admin.id, bob.id, 50).initiated_by == admin.id
    assert transfer(db, alice.id, bob.id, 10).initiated_by == alice.id


def test_history_lists_movements_newest_first(db, users, admin):
    """FR-013, FR-015..018."""
    alice, bob, carol = users
    assert get_history(db, bob.id) == ([], 0)  # UC-03 alternative: empty history
    with pytest.raises(WalletNotFound):
        get_history(db, carol.id)

    issue(db, admin.id, bob.id, 50)
    transfer(db, bob.id, alice.id, 20)

    items, total = get_history(db, bob.id)
    assert total == 2
    sent, issued = items
    assert (sent["kind"], sent["direction"], sent["delta"], sent["amount"]) == ("transfer", "out", -20, 20)
    assert sent["source"]["user_id"] == bob.id and sent["destination"]["user_id"] == alice.id
    assert sent["destination"]["nickname"] == "alice"
    assert sent["completed_at"] is not None
    assert (issued["kind"], issued["direction"], issued["delta"]) == ("issuance", "in", 50)
    assert issued["source"]["kind"] == "issuance" and issued["source"]["user_id"] is None

    # Alice sees the same transfer from the other side; paging works.
    assert get_history(db, alice.id)[0][0]["direction"] == "in"
    assert [i["id"] for i in get_history(db, bob.id, limit=1, offset=1)[0]] == [issued["id"]]
