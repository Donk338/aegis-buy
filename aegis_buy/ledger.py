"""Receipts ledger — every purchase attempt (paid, blocked, failed) hits sqlite."""
import json
import os
import sqlite3
import time
from datetime import datetime, timezone

DEFAULT_PATH = "~/.aegis-buy/ledger.db"
SPEND_STATUSES = ("paid",)  # statuses that count as money out the door

SCHEMA = """
CREATE TABLE IF NOT EXISTS purchases(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL NOT NULL,
    url TEXT NOT NULL,
    price_usd REAL,
    status TEXT NOT NULL,
    tx TEXT,
    receipt_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_purchases_ts ON purchases(ts);
"""


class Ledger:
    def __init__(self, path: str | None = None):
        p = path or os.environ.get("AEGIS_BUY_LEDGER") or DEFAULT_PATH
        self.path = os.path.expanduser(p)
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with self._conn() as c:
            c.executescript(SCHEMA)

    def _conn(self):
        return sqlite3.connect(self.path)

    def record(self, url: str, price_usd: float | None, status: str,
               tx: str | None = None, receipt: dict | str | None = None) -> int:
        """Insert a row; returns row id. status: paid|blocked|failed|dry_run|free."""
        rj = None
        if receipt is not None:
            rj = receipt if isinstance(receipt, str) else json.dumps(receipt)
        with self._conn() as c:
            cur = c.execute(
                "INSERT INTO purchases(ts,url,price_usd,status,tx,receipt_json) VALUES(?,?,?,?,?,?)",
                (time.time(), url, price_usd, status, tx, rj))
            return cur.lastrowid

    def _day_start(self) -> float:
        now = datetime.now(timezone.utc)
        return now.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    def day_spend(self) -> float:
        """USD actually paid since UTC midnight."""
        q = f"SELECT COALESCE(SUM(price_usd),0) FROM purchases WHERE ts>=? AND status IN ({','.join('?'*len(SPEND_STATUSES))})"
        with self._conn() as c:
            return float(c.execute(q, (self._day_start(), *SPEND_STATUSES)).fetchone()[0])

    def total_spend(self) -> float:
        q = f"SELECT COALESCE(SUM(price_usd),0) FROM purchases WHERE status IN ({','.join('?'*len(SPEND_STATUSES))})"
        with self._conn() as c:
            return float(c.execute(q, SPEND_STATUSES).fetchone()[0])

    def stats(self) -> dict:
        with self._conn() as c:
            by_status = dict(c.execute(
                "SELECT status, COUNT(*) FROM purchases GROUP BY status").fetchall())
            n = c.execute("SELECT COUNT(*) FROM purchases").fetchone()[0]
            last = c.execute(
                "SELECT ts,url,price_usd,status,tx FROM purchases ORDER BY id DESC LIMIT 5").fetchall()
        return {
            "purchases": n,
            "by_status": by_status,
            "day_spend_usd": round(self.day_spend(), 6),
            "total_spend_usd": round(self.total_spend(), 6),
            "recent": [{"ts": r[0], "url": r[1], "price_usd": r[2], "status": r[3], "tx": r[4]}
                       for r in last],
            "ledger_path": self.path,
        }
