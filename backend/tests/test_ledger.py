import pytest
from sqlalchemy import select, update

from app.models import LedgerEntry, LedgerTransaction, Wallet
from app.services.ledger_service import (
    UnbalancedTransaction,
    compute_transaction_hash,
    record_transaction,
    verify_chain,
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


@pytest.fixture
def chain(db, wallets):
    """issuance -> Alice 100, then Alice -> Bob 30."""
    issuance, alice, bob = wallets
    first = record_transaction(db, "issuance", [(issuance.id, -100), (alice.id, 100)])
    second = record_transaction(db, "transfer", [(alice.id, -30), (bob.id, 30)])
    return first, second


def test_untouched_chain_is_valid(db, chain):
    assert verify_chain(db)


def test_detects_edited_amount(db, chain, wallets):
    first, _ = chain
    _, alice, _ = wallets

    # Someone with database access gives Alice 1000 instead of 100.
    db.execute(
        update(LedgerEntry)
        .where(LedgerEntry.transaction_id == first.id, LedgerEntry.wallet_id == alice.id)
        .values(amount=1000)
    )

    assert not verify_chain(db)


def test_detects_edit_even_if_hash_is_recomputed(db, chain, wallets):
    first, _ = chain
    issuance, alice, _ = wallets
    forged = [(issuance.id, -1000), (alice.id, 1000)]

    # A smarter attacker also fixes the hash of the edited transaction...
    for wallet_id, amount in forged:
        db.execute(
            update(LedgerEntry)
            .where(LedgerEntry.transaction_id == first.id, LedgerEntry.wallet_id == wallet_id)
            .values(amount=amount)
        )
    db.execute(
        update(LedgerTransaction)
        .where(LedgerTransaction.id == first.id)
        .values(hash=compute_transaction_hash(first.prev_hash, "issuance", forged))
    )

    # ...but the next transaction still points at the old hash.
    assert not verify_chain(db)


def test_detects_deleted_transaction(db, chain):
    first, _ = chain

    db.execute(LedgerEntry.__table__.delete().where(LedgerEntry.transaction_id == first.id))
    db.execute(LedgerTransaction.__table__.delete().where(LedgerTransaction.id == first.id))

    assert not verify_chain(db)
