"""WalletService: balances and token transfers (UC-03, UC-04, UC-05)."""


def get_balance(db, user_id: int) -> int:
    """TODO (FR-012)."""
    raise NotImplementedError


def transfer(db, sender_id: int, receiver_id: int, amount: int):
    """Atomic user-to-user transfer. Follows the UC-04 sequence diagram.

    TODO:
      with db.begin():                                   # begin()
          wallets = SELECT * FROM wallets
                    WHERE user_id IN (sender, receiver)
                    ORDER BY id FOR UPDATE               # lockWallets(); fixed order avoids deadlocks
          if sender.balance < amount:
              raise InsufficientFunds                    # rollback() happens automatically (FR-020, FR-023)
          sender.balance -= amount                       # debitAndCredit()
          receiver.balance += amount
          ledger_service.record_transaction(             # recordTransfer()
              db, "transfer", [(sender.id, -amount), (receiver.id, amount)])
      # leaving the block = commit()
    """
    raise NotImplementedError


def issue(db, admin_id: int, user_id: int, amount: int):
    """Admin-only issuance (FR-025, FR-026): issuance wallet -amount, user +amount."""
    raise NotImplementedError
