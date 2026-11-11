# Wallet and ledger API

All routes need `Authorization: Bearer <access_token>` (see [AUTH_API.md](AUTH_API.md)).
Amounts are whole tokens. Users are addressed by nickname.

| Method | Path | Who | Purpose | Requirements |
|---|---|---|---|---|
| GET | `/api/wallet` | any user | Current balance | FR-012 |
| GET | `/api/wallet/history?limit=50&offset=0` | any user | Own token movements, newest first | FR-013 |
| POST | `/api/transfers/preview` | any user | Check a transfer and show its details; moves nothing | FR-019, FR-020 |
| POST | `/api/transfers/confirm` | the sender | Commit a previewed transfer | FR-019 .. FR-024 |
| POST | `/api/admin/issue` | admin only | Issue new tokens to a user | FR-025 .. FR-027 |

## Transfer: preview, then confirm

```
POST /api/transfers/preview      {"recipient": "bob", "amount": 30}
200  {"transfer_id": 7, "recipient": {"id": 2, "nickname": "bob"}, "amount": 30,
      "balance": 100, "balance_after": 70, "expires_at": "2026-11-11T16:05:00Z"}

POST /api/transfers/confirm      {"transfer_id": 7}
200  <ledger record>
```

The preview is stored as a pending row in `transfer_requests` and can be confirmed
once, by the sender, within `TRANSFER_CONFIRMATION_TTL_MINUTES` (default 5). A
preview that is never confirmed moves no tokens.

## Ledger record

Returned by confirm and issue, and listed in the history:

```json
{
  "id": 12,
  "kind": "transfer",
  "source":      {"wallet_id": 3, "kind": "user", "user_id": 1, "nickname": "alice"},
  "destination": {"wallet_id": 4, "kind": "user", "user_id": 2, "nickname": "bob"},
  "amount": 30,
  "completed_at": "2026-11-11T16:01:12Z",
  "hash": "9f2c…",
  "initiated_by": 1
}
```

For an issuance the source is the system wallet (`"kind": "issuance"`, no user) and
`initiated_by` is the administrator's user id. History items add `"direction"`
(`"in"` or `"out"`) and `"delta"`, the signed change to the caller's balance.

## Errors

| Status | When |
|---|---|
| 400 | Transfer to yourself |
| 401 | Missing or invalid token |
| 403 | Issuance by a non-administrator |
| 404 | Unknown recipient, no wallet, or unknown `transfer_id` |
| 409 | Insufficient tokens, preview expired, or transfer already confirmed |
| 422 | Malformed body (amount not a positive integer, unknown field) |

## Updating an existing local database

`python -m app.init_db` creates the new `transfer_requests` table but does not add
columns to tables that already exist. Run this once:

```bash
docker compose exec db psql -U provena -d provena -c \
  "ALTER TABLE ledger_transactions ADD COLUMN IF NOT EXISTS initiated_by INTEGER REFERENCES users(id); CREATE INDEX IF NOT EXISTS ix_ledger_transactions_initiated_by ON ledger_transactions (initiated_by);"
python -m app.init_db
```
