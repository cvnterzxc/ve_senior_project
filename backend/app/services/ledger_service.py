"""LedgerService: double-entry records and the tamper-evident hash chain."""

import hashlib
import json

GENESIS_HASH = "0" * 64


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


def record_transaction(db, kind: str, entries: list[tuple[int, int]]):
    """Insert a LedgerTransaction + its LedgerEntry rows.

    TODO (UC-04 step 2.2.1.2.3.4):
      1. assert sum(amount) == 0  -> tokens are only moved, never created (FR-024)
      2. read the latest hash: SELECT hash ... ORDER BY id DESC LIMIT 1 FOR UPDATE
         (or GENESIS_HASH if the table is empty)
      3. compute_transaction_hash(prev_hash, kind, entries)
      4. insert the transaction and its entries
    Must be called inside the caller's open transaction.
    """
    raise NotImplementedError


def verify_chain(db) -> bool:
    """TODO: walk ledger_transactions in id order and recompute every hash."""
    raise NotImplementedError
