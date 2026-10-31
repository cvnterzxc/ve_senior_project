from app.services.asset_service import compute_image_hash
from app.services.auth_service import is_allowed_email
from app.services.ledger_service import GENESIS_HASH, compute_transaction_hash


def test_same_image_same_hash():
    assert compute_image_hash(b"pixels") == compute_image_hash(b"pixels")
    assert compute_image_hash(b"pixels") != compute_image_hash(b"pixelz")


def test_chain_detects_tampering():
    h1 = compute_transaction_hash(GENESIS_HASH, "issuance", [(1, -100), (2, 100)])
    h2 = compute_transaction_hash(h1, "transfer", [(2, -30), (3, 30)])

    tampered_h1 = compute_transaction_hash(GENESIS_HASH, "issuance", [(1, -1000), (2, 1000)])
    assert tampered_h1 != h1
    assert compute_transaction_hash(tampered_h1, "transfer", [(2, -30), (3, 30)]) != h2


def test_institutional_email_only():
    assert is_allowed_email("student@university.edu")
    assert not is_allowed_email("someone@gmail.com")
