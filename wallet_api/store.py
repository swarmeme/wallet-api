"""SQLite persistence and correctness rules for the wallet domain."""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


class WalletError(Exception):
    """Base class for expected wallet errors."""


class InvalidAmount(WalletError):
    pass


class AccountNotFound(WalletError):
    pass


class AccountAlreadyExists(WalletError):
    pass


class InsufficientFunds(WalletError):
    pass


class InvalidTransfer(WalletError):
    pass


class WalletStore:
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)
        self._initialize()

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.database_path, timeout=10, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 10000")
        try:
            yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS accounts (
                    account_id TEXT PRIMARY KEY,
                    balance_paise INTEGER NOT NULL DEFAULT 0 CHECK (balance_paise >= 0)
                )
                """
            )

    @staticmethod
    def _positive_amount(amount_paise: int) -> None:
        # bool is an int subclass, but should not be accepted as money.
        if isinstance(amount_paise, bool) or not isinstance(amount_paise, int) or amount_paise <= 0:
            raise InvalidAmount("amount_paise must be a positive integer")

    def create_account(self, account_id: str | None = None) -> dict:
        account_id = account_id or str(uuid.uuid4())
        if not isinstance(account_id, str) or not account_id.strip():
            raise InvalidTransfer("account_id must be a non-empty string")
        try:
            with self._connection() as connection:
                connection.execute(
                    "INSERT INTO accounts (account_id, balance_paise) VALUES (?, 0)",
                    (account_id,),
                )
        except sqlite3.IntegrityError as exc:
            raise AccountAlreadyExists(f"account {account_id!r} already exists") from exc
        return {"account_id": account_id, "balance_paise": 0}

    def balance(self, account_id: str) -> int:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT balance_paise FROM accounts WHERE account_id = ?", (account_id,)
            ).fetchone()
        if row is None:
            raise AccountNotFound(f"account {account_id!r} does not exist")
        return int(row["balance_paise"])

    def deposit(self, account_id: str, amount_paise: int) -> int:
        self._positive_amount(amount_paise)
        with self._connection() as connection:
            result = connection.execute(
                "UPDATE accounts SET balance_paise = balance_paise + ? WHERE account_id = ?",
                (amount_paise, account_id),
            )
            if result.rowcount != 1:
                raise AccountNotFound(f"account {account_id!r} does not exist")
            return self.balance_from_connection(connection, account_id)

    @staticmethod
    def balance_from_connection(connection: sqlite3.Connection, account_id: str) -> int:
        row = connection.execute(
            "SELECT balance_paise FROM accounts WHERE account_id = ?", (account_id,)
        ).fetchone()
        assert row is not None
        return int(row["balance_paise"])

    def transfer(self, from_account_id: str, to_account_id: str, amount_paise: int) -> dict:
        self._positive_amount(amount_paise)
        if from_account_id == to_account_id:
            raise InvalidTransfer("source and destination must be different accounts")

        with self._connection() as connection:
            try:
                # Acquiring the write lock first makes the balance check and the two
                # updates one serializable operation, even with simultaneous requests.
                connection.execute("BEGIN IMMEDIATE")
                source = connection.execute(
                    "SELECT balance_paise FROM accounts WHERE account_id = ?", (from_account_id,)
                ).fetchone()
                destination = connection.execute(
                    "SELECT balance_paise FROM accounts WHERE account_id = ?", (to_account_id,)
                ).fetchone()
                if source is None:
                    raise AccountNotFound(f"account {from_account_id!r} does not exist")
                if destination is None:
                    raise AccountNotFound(f"account {to_account_id!r} does not exist")
                if int(source["balance_paise"]) < amount_paise:
                    raise InsufficientFunds("transfer would make the source balance negative")

                connection.execute(
                    "UPDATE accounts SET balance_paise = balance_paise - ? WHERE account_id = ?",
                    (amount_paise, from_account_id),
                )
                connection.execute(
                    "UPDATE accounts SET balance_paise = balance_paise + ? WHERE account_id = ?",
                    (amount_paise, to_account_id),
                )
                balances = {
                    "from_account_id": from_account_id,
                    "to_account_id": to_account_id,
                    "amount_paise": amount_paise,
                    "from_balance_paise": self.balance_from_connection(connection, from_account_id),
                    "to_balance_paise": self.balance_from_connection(connection, to_account_id),
                }
                connection.execute("COMMIT")
                return balances
            except Exception:
                if connection.in_transaction:
                    connection.execute("ROLLBACK")
                raise

