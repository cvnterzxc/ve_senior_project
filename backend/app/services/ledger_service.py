"""LedgerService: double-entry records and the tamper-evident hash chain."""

import hashlib
import json
from itertools import groupby

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.models.ledger import LedgerEntry, LedgerTransaction

GENESIS_HASH = "0" * 64

# Arbitrary constant: every writer takes this advisory lock, so appends to the
# chain happen one at a time.
LEDGER_LOCK_KEY = 7_406_255


class UnbalancedTransaction(ValueError):
    """Entries do not sum to zero, or are empty / contain a zero amount."""


def compute_transaction_hash(prev_hash: str, kind: str, entries: list[tuple[int, int]]) -> str:
    """Hash of one ledger transaction, chained to the previous one.

    `entries` is a list of (wallet_id, amount). Changing any past entry changes
    its hash and breaks every hash after it, so re-running this over the whole
    table detects tampering.
    """
    payload = json.dumps(
        {"prev": prev_hash, "kind": kind, "entries": sorted(entries)},
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode()).hexdigest()


def record_transaction(db: Session, kind: str, entries: list[tuple[int, int]]) -> LedgerTransaction:
    """Insert a LedgerTransaction + its LedgerEntry rows (UC-04 step 2.2.1.2.3.4).

    Must be called inside the caller's open transaction, so the ledger record
    commits or rolls back together with the balance changes.
    """
    # 1. Double-entry: tokens are only moved, never created or destroyed (FR-024).
    if not entries or any(amount == 0 for _, amount in entries):
        raise UnbalancedTransaction("entries must be non-empty and non-zero")
    if sum(amount for _, amount in entries) != 0:
        raise UnbalancedTransaction("entries must sum to zero")

    # 2. Serialise writers. Locking the last row with FOR UPDATE is not enough:
    #    a waiting writer would wake up still holding the old "last" row and
    #    fork the chain. The lock is released automatically on commit/rollback.
    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": LEDGER_LOCK_KEY})

    prev_hash = db.scalar(
        select(LedgerTransaction.hash).order_by(LedgerTransaction.id.desc()).limit(1)
    ) or GENESIS_HASH

    # 3. Chain this transaction to the previous one.
    tx = LedgerTransaction(
        kind=kind,
        prev_hash=prev_hash,
        hash=compute_transaction_hash(prev_hash, kind, entries),
    )
    db.add(tx)
    db.flush()  # assigns tx.id, needed by the entries

    # 4. One row per side (FR-015..017); created_at gives the time (FR-018).
    db.add_all(
        LedgerEntry(transaction_id=tx.id, wallet_id=wallet_id, amount=amount)
        for wallet_id, amount in entries
    )
    db.flush()
    return tx


def verify_chain(db: Session) -> bool:
    """Walk the ledger in id order and recompute every hash.

    Returns False if any past transaction or entry was edited, deleted or
    reordered. Limitation of Option B: someone who can rewrite the whole table
    can also recompute every hash; anchoring (Option C) is the Spring fix.
    """
    # One statement = one consistent snapshot, even while new transfers commit.
    rows = db.execute(
        select(
            LedgerTransaction.id,
            LedgerTransaction.kind,
            LedgerTransaction.prev_hash,
            LedgerTransaction.hash,
            LedgerEntry.wallet_id,
            LedgerEntry.amount,
        )
        .join(LedgerEntry, LedgerEntry.transaction_id == LedgerTransaction.id)
        .order_by(LedgerTransaction.id)
    ).all()

    expected_prev = GENESIS_HASH
    for _, group in groupby(rows, key=lambda row: row.id):
        group = list(group)
        tx = group[0]
        entries = [(row.wallet_id, row.amount) for row in group]

        if tx.prev_hash != expected_prev:
            return False  # a transaction was removed or reordered
        if compute_transaction_hash(tx.prev_hash, tx.kind, entries) != tx.hash:
            return False  # its kind or entries were changed
        expected_prev = tx.hash
    return True
