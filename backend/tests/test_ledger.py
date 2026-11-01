import pytest
from sqlalchemy import select

from app.models import LedgerEntry, Wallet
from app.services.ledger_service import (
    UnbalancedTransaction,
    compute_transaction_hash,
    record_transaction,
)


@pytest.fixture
def wallets(db):
    issuance = Wallet(kind="issuance")
    alice = Wallet(kind="user")
    bob = Wallet(kind="user")
    db.add_all([issuance, alice, bob])
    db.flush()
    return issuance, alice, bob


def test_records_transaction_and_entries(db, wallets):
    issuance, alice, _ = wallets

    tx = record_transaction(db, "issuance", [(issuance.id, -100), (alice.id, 100)])

    entries = db.scalars(select(LedgerEntry).where(LedgerEntry.transaction_id == tx.id)).all()
    assert sorted((e.wallet_id, e.amount) for e in entries) == sorted(
        [(issuance.id, -100), (alice.id, 100)]
    )
    assert tx.hash == compute_transaction_hash(
        tx.prev_hash, "issuance", [(issuance.id, -100), (alice.id, 100)]
    )


def test_each_transaction_chains_to_the_previous(db, wallets):
    issuance, alice, bob = wallets

    first = record_transaction(db, "issuance", [(issuance.id, -100), (alice.id, 100)])
    second = record_transaction(db, "transfer", [(alice.id, -30), (bob.id, 30)])

    assert second.prev_hash == first.hash


@pytest.mark.parametrize(
    "entries",
    [
        [],  # nothing to record
        [(1, -100), (2, 90)],  # 10 tokens would disappear
        [(1, 50)],  # tokens created from nothing
        [(1, 0), (2, 0)],  # empty movement
    ],
)
def test_rejects_unbalanced_entries(db, entries):
    with pytest.raises(UnbalancedTransaction):
        record_transaction(db, "transfer", entries)
