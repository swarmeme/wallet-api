# Wallet API

A deliberately small HTTP API for wallets holding balances in **paise**. It uses
only Python's standard library and SQLite, so the data is durable and there is
nothing to install.

## Run

Requires Python 3.10+.

```bash
python -m wallet_api
```

The server listens on `http://127.0.0.1:8000` and stores data in `wallet.db`.
Set `WALLET_DB=/path/to/wallet.db` or `PORT=8080` to change either default.

## API

All monetary values are integer `amount_paise` values; floats are rejected.

| Method | Path | Body | Result |
| --- | --- | --- | --- |
| `POST` | `/accounts` | `{"account_id":"alice"}` (optional) | Creates an account with a zero balance. |
| `POST` | `/accounts/{account_id}/deposits` | `{"amount_paise":1000}` | Adds money to an account. |
| `POST` | `/transfers` | `{"from_account_id":"alice","to_account_id":"bob","amount_paise":250}` | Moves money atomically. |
| `GET` | `/accounts/{account_id}/balance` | — | Gets the current balance. |

Example:

```bash
curl -X POST localhost:8000/accounts -H 'content-type: application/json' -d '{"account_id":"alice"}'
curl -X POST localhost:8000/accounts/alice/deposits -H 'content-type: application/json' -d '{"amount_paise":500}'
curl -X POST localhost:8000/accounts -H 'content-type: application/json' -d '{"account_id":"bob"}'
curl -X POST localhost:8000/transfers -H 'content-type: application/json' -d '{"from_account_id":"alice","to_account_id":"bob","amount_paise":125}'
curl localhost:8000/accounts/alice/balance
```

Invalid input gets `400`; missing accounts get `404`; a duplicate account gets
`409`; and an unaffordable transfer gets `422`. Successful mutations return
the affected balance(s).

## Test

```bash
python -m unittest discover -s tests -v
```

The tests include successful and rejected transfers, plus concurrent transfers
which preserve the total balance.

## Design notes

Transfers run in a SQLite `BEGIN IMMEDIATE` transaction. This obtains a write
lock before inspecting balances, updates both accounts in the same transaction,
and rolls everything back on failure. SQLite's WAL mode makes the database
file persist across restarts while allowing readers during writes.

With more time, I would add idempotency keys for mutation endpoints, an
append-only transaction ledger/audit trail, authentication, and migrations.

