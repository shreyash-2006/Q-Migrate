"""Atomic SQLite banking ledger for Q-MIGRATE transaction simulation."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional


class Ledger:
    """SQLite-backed double-entry-invariant ledger with atomic transfers."""

    def __init__(
        self,
        db_path: str | Path = ":memory:",
        account_count: int = 20,
        initial_balance: int = 10_000,
    ) -> None:
        self.db_path = str(db_path)
        self.conn = sqlite3.connect(self.db_path, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.expected_total = 0
        self._init_schema()
        if account_count > 0:
            self.seed_accounts(count=account_count, initial_balance=initial_balance)

    def _init_schema(self) -> None:
        cur = self.conn.cursor()
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                balance INTEGER NOT NULL CHECK(balance >= 0)
            )
            """
        )
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS transactions (
                id TEXT PRIMARY KEY,
                "from" TEXT NOT NULL,
                "to" TEXT NOT NULL,
                amount INTEGER NOT NULL CHECK(amount > 0),
                status TEXT NOT NULL,
                signature TEXT NOT NULL
            )
            """
        )
        cur.close()

    def seed_accounts(self, count: int = 20, initial_balance: int = 10_000) -> list[str]:
        """Reset and seed `count` accounts each with `initial_balance`."""
        account_ids = [f"acc_{i:02d}" for i in range(1, count + 1)]
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            cur.execute("DELETE FROM transactions")
            cur.execute("DELETE FROM accounts")
            cur.executemany(
                "INSERT INTO accounts (id, balance) VALUES (?, ?)",
                [(aid, initial_balance) for aid in account_ids],
            )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        finally:
            cur.close()
        self.expected_total = count * initial_balance
        return account_ids

    def transfer(
        self,
        tx_id: str,
        from_account: str,
        to_account: str,
        amount: int,
        signature: str,
    ) -> bool:
        """Atomically debit `from_account`, credit `to_account`, and log tx."""
        if amount <= 0 or from_account == to_account:
            raise ValueError("Transfer requires positive amount and distinct accounts")

        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            row_from = cur.execute(
                "SELECT balance FROM accounts WHERE id = ?", (from_account,)
            ).fetchone()
            row_to = cur.execute(
                "SELECT balance FROM accounts WHERE id = ?", (to_account,)
            ).fetchone()
            if row_from is None or row_to is None:
                raise ValueError(f"Unknown account in transfer: {from_account} -> {to_account}")

            if int(row_from["balance"]) < amount:
                cur.execute(
                    'INSERT INTO transactions (id, "from", "to", amount, status, signature) '
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (tx_id, from_account, to_account, amount, "rejected_insufficient_funds", signature),
                )
                cur.execute("COMMIT")
                return False

            cur.execute(
                "UPDATE accounts SET balance = balance - ? WHERE id = ?",
                (amount, from_account),
            )
            cur.execute(
                "UPDATE accounts SET balance = balance + ? WHERE id = ?",
                (amount, to_account),
            )
            cur.execute(
                'INSERT INTO transactions (id, "from", "to", amount, status, signature) '
                "VALUES (?, ?, ?, ?, ?, ?)",
                (tx_id, from_account, to_account, amount, "committed", signature),
            )
            cur.execute("COMMIT")
            return True
        except Exception:
            cur.execute("ROLLBACK")
            raise
        finally:
            cur.close()

    def record_rejected(
        self,
        tx_id: str,
        from_account: str,
        to_account: str,
        amount: int,
        signature: str,
        status: str = "rejected_bad_signature",
    ) -> None:
        """Record a rejected transaction without modifying account balances."""
        cur = self.conn.cursor()
        cur.execute("BEGIN IMMEDIATE")
        try:
            cur.execute(
                'INSERT INTO transactions (id, "from", "to", amount, status, signature) '
                "VALUES (?, ?, ?, ?, ?, ?)",
                (tx_id, from_account, to_account, amount, status, signature),
            )
            cur.execute("COMMIT")
        except Exception:
            cur.execute("ROLLBACK")
            raise
        finally:
            cur.close()

    def get_balance(self, account_id: str) -> Optional[int]:
        row = self.conn.execute(
            "SELECT balance FROM accounts WHERE id = ?", (account_id,)
        ).fetchone()
        return int(row["balance"]) if row is not None else None

    def total_balance(self) -> int:
        row = self.conn.execute("SELECT COALESCE(SUM(balance), 0) AS total FROM accounts").fetchone()
        return int(row["total"])

    def is_balanced(self) -> bool:
        return self.total_balance() == self.expected_total

    def list_transactions(self) -> list[dict]:
        rows = self.conn.execute(
            'SELECT id, "from", "to", amount, status, signature FROM transactions'
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self.conn.close()
