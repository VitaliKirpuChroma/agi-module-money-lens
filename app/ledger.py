"""The ledger: every transaction ever imported, in one SQLite file, with the
imports, remembered file layouts, learned category rules, budgets, account
balances and what events were already sent. Imports are deduplicated on
account, date, amount and normalised description, counting repeats, so an
overlapping re-export adds only the rows that are new."""

import datetime as dt
import json
import time
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from kit import Store

from .normalize import phrase_in

MIGRATIONS = [
    """
    CREATE TABLE tx (
        id INTEGER PRIMARY KEY,
        account TEXT NOT NULL,
        day TEXT NOT NULL,
        cents INTEGER NOT NULL,
        currency TEXT NOT NULL,
        description TEXT NOT NULL,
        merchant TEXT NOT NULL,
        dkey TEXT NOT NULL,
        category TEXT NOT NULL,
        source TEXT NOT NULL,
        balance INTEGER,
        fitid TEXT NOT NULL DEFAULT '',
        import_id INTEGER NOT NULL
    );
    CREATE INDEX tx_day ON tx(day);
    CREATE INDEX tx_key ON tx(account, day, cents, dkey);
    CREATE INDEX tx_merchant ON tx(merchant);
    CREATE TABLE imports (
        id INTEGER PRIMARY KEY, at REAL NOT NULL, name TEXT NOT NULL, format TEXT NOT NULL,
        signature TEXT NOT NULL, account TEXT NOT NULL, added INTEGER NOT NULL DEFAULT 0,
        skipped INTEGER NOT NULL DEFAULT 0, first_day TEXT, last_day TEXT
    );
    CREATE TABLE layouts (
        signature TEXT PRIMARY KEY, format TEXT NOT NULL, layout TEXT NOT NULL,
        uses INTEGER NOT NULL DEFAULT 0, updated REAL NOT NULL
    );
    CREATE TABLE rules (pattern TEXT PRIMARY KEY, category TEXT NOT NULL, created REAL NOT NULL);
    CREATE TABLE budgets (category TEXT NOT NULL, month TEXT NOT NULL, cents INTEGER NOT NULL,
                          PRIMARY KEY (category, month));
    CREATE TABLE balances (account TEXT PRIMARY KEY, day TEXT NOT NULL, cents INTEGER NOT NULL, currency TEXT NOT NULL);
    CREATE TABLE seen (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    """,
]


@dataclass
class Txn:
    id: int
    account: str
    day: dt.date
    cents: int
    currency: str
    description: str
    merchant: str
    category: str
    source: str

    def as_dict(self) -> Dict:
        return {"id": self.id, "account": self.account, "date": self.day.isoformat(), "cents": self.cents,
                "amount": self.cents / 100, "currency": self.currency, "description": self.description,
                "merchant": self.merchant, "category": self.category, "source": self.source}


def _txn(row) -> Txn:
    return Txn(row["id"], row["account"], dt.date.fromisoformat(row["day"]), row["cents"], row["currency"],
               row["description"], row["merchant"], row["category"], row["source"])


COLUMNS = "id, account, day, cents, currency, description, merchant, category, source"


class Ledger:
    def __init__(self, store: Store):
        self.db = store

    def layout(self, signature: str) -> Optional[Dict]:
        row = self.db.one("SELECT layout FROM layouts WHERE signature=?", (signature,))
        return json.loads(row["layout"]) if row else None

    def remember_layout(self, signature: str, fmt: str, layout: Dict) -> None:
        self.db.run("INSERT INTO layouts(signature, format, layout, uses, updated) VALUES(?,?,?,1,?) "
                    "ON CONFLICT(signature) DO UPDATE SET layout=excluded.layout, uses=uses+1, updated=excluded.updated",
                    (signature, fmt, json.dumps(layout, default=str), time.time()))

    def layout_uses(self, signature: str) -> int:
        return int(self.db.value("SELECT uses FROM layouts WHERE signature=?", (signature,), 0))

    def rules(self) -> List[Tuple[str, str]]:
        return [(r["pattern"], r["category"]) for r in self.db.rows("SELECT pattern, category FROM rules")]

    def set_rule(self, pattern: str, category: str) -> None:
        self.db.run("INSERT INTO rules(pattern, category, created) VALUES(?,?,?) "
                    "ON CONFLICT(pattern) DO UPDATE SET category=excluded.category", (pattern, category, time.time()))

    def add(self, rows: Sequence[Dict], meta: Dict) -> Tuple[List[int], int]:
        added: List[int] = []
        skipped = 0
        in_file: Counter = Counter()
        with self.db.tx() as c:
            import_id = c.execute("INSERT INTO imports(at, name, format, signature, account) VALUES(?,?,?,?,?)",
                                  (time.time(), meta["name"], meta["format"], meta.get("signature", ""),
                                   meta.get("account", ""))).lastrowid
            for r in rows:
                key = (r["account"], r["day"], r["cents"], r["dkey"])
                if r.get("fitid") and c.execute("SELECT 1 FROM tx WHERE account=? AND fitid=? AND import_id<>?",
                                                (r["account"], r["fitid"], import_id)).fetchone():
                    skipped += 1
                    continue
                in_file[key] += 1
                before = c.execute("SELECT COUNT(*) FROM tx WHERE account=? AND day=? AND cents=? AND dkey=? "
                                   "AND import_id<>?", key + (import_id,)).fetchone()[0]
                if in_file[key] <= before:
                    skipped += 1
                    continue
                added.append(c.execute(
                    "INSERT INTO tx(account, day, cents, currency, description, merchant, dkey, category, source, "
                    "balance, fitid, import_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (r["account"], r["day"], r["cents"], r["currency"], r["description"], r["merchant"], r["dkey"],
                     r["category"], r["source"], r.get("balance"), r.get("fitid") or "", import_id)).lastrowid)
            days = sorted(r["day"] for r in rows)
            c.execute("UPDATE imports SET added=?, skipped=?, first_day=?, last_day=? WHERE id=?",
                      (len(added), skipped, days[0] if days else None, days[-1] if days else None, import_id))
        return added, skipped

    def txns(self, start: Optional[dt.date] = None, end: Optional[dt.date] = None) -> List[Txn]:
        sql, args = f"SELECT {COLUMNS} FROM tx WHERE 1=1", []
        if start:
            sql += " AND day>=?"
            args.append(start.isoformat())
        if end:
            sql += " AND day<?"
            args.append(end.isoformat())
        return [_txn(r) for r in self.db.rows(sql + " ORDER BY day, id", args)]

    def by_ids(self, ids: Sequence[int]) -> List[Txn]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        return [_txn(r) for r in self.db.rows(f"SELECT {COLUMNS} FROM tx WHERE id IN ({marks})", list(ids))]

    def search(self, *, start: Optional[dt.date] = None, end: Optional[dt.date] = None, text: str = "",
               category: str = "", account: str = "", min_abs: Optional[int] = None, max_abs: Optional[int] = None,
               direction: str = "all", sort: str = "newest", limit: int = 30, offset: int = 0) -> Tuple[List[Txn], int, int]:
        where, args = ["1=1"], []
        if start:
            where.append("day>=?")
            args.append(start.isoformat())
        if end:
            where.append("day<?")
            args.append(end.isoformat())
        if text:
            where.append("(description LIKE ? OR merchant LIKE ?)")
            args += [f"%{text}%", f"%{text}%"]
        if category:
            where.append("category=?")
            args.append(category)
        if account:
            where.append("account=?")
            args.append(account)
        if min_abs is not None:
            where.append("ABS(cents)>=?")
            args.append(min_abs)
        if max_abs is not None:
            where.append("ABS(cents)<=?")
            args.append(max_abs)
        if direction == "out":
            where.append("cents<0")
        elif direction == "in":
            where.append("cents>0")
        clause = " AND ".join(where)
        order = {"newest": "day DESC, id DESC", "oldest": "day, id", "largest": "ABS(cents) DESC, day DESC"}.get(sort, "day DESC, id DESC")
        total = self.db.one(f"SELECT COUNT(*) AS n, COALESCE(SUM(cents),0) AS s FROM tx WHERE {clause}", args)
        rows = self.db.rows(f"SELECT {COLUMNS} FROM tx WHERE {clause} ORDER BY {order} LIMIT ? OFFSET ?",
                            args + [limit, offset])
        return [_txn(r) for r in rows], int(total["n"]), int(total["s"])

    def set_category(self, ids: Sequence[int], category: str, source: str = "manual") -> int:
        changed = 0
        ids = list(ids)
        with self.db.tx() as c:
            for i in range(0, len(ids), 500):
                part = ids[i:i + 500]
                marks = ",".join("?" * len(part))
                changed += c.execute(f"UPDATE tx SET category=?, source=? WHERE id IN ({marks})",
                                     [category, source] + part).rowcount
        return changed

    def apply_rule(self, pattern: str, category: str) -> List[int]:
        ids = [r["id"] for r in self.db.rows("SELECT id, dkey FROM tx") if phrase_in(pattern, r["dkey"])]
        self.set_category(ids, category, "rule")
        return ids

    def set_budget(self, category: str, month: str, cents: int) -> None:
        if cents <= 0:
            self.db.run("DELETE FROM budgets WHERE category=? AND month=?", (category, month))
        else:
            self.db.run("INSERT INTO budgets(category, month, cents) VALUES(?,?,?) "
                        "ON CONFLICT(category, month) DO UPDATE SET cents=excluded.cents", (category, month, cents))

    def budgets(self, month: str) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for r in self.db.rows("SELECT category, month, cents FROM budgets WHERE month IN ('*', ?) ORDER BY month='*' DESC", (month,)):
            out[r["category"]] = r["cents"]
        return out

    def budget_count(self) -> int:
        return int(self.db.value("SELECT COUNT(*) FROM budgets", (), 0))

    def set_balance(self, account: str, day: dt.date, cents: int, currency: str) -> None:
        self.db.run("INSERT INTO balances(account, day, cents, currency) VALUES(?,?,?,?) "
                    "ON CONFLICT(account) DO UPDATE SET day=excluded.day, cents=excluded.cents, currency=excluded.currency "
                    "WHERE excluded.day>=balances.day", (account, day.isoformat(), cents, currency))

    def balances(self) -> List[Dict]:
        return [{"account": r["account"], "day": dt.date.fromisoformat(r["day"]), "cents": r["cents"], "currency": r["currency"]}
                for r in self.db.rows("SELECT * FROM balances ORDER BY account")]

    def seen(self, key: str) -> Optional[str]:
        return self.db.value("SELECT value FROM seen WHERE key=?", (key,))

    def mark(self, key: str, value: str = "1") -> None:
        self.db.run("INSERT INTO seen(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))

    def stats(self) -> Dict:
        row = self.db.one("SELECT COUNT(*) AS n, MIN(day) AS first, MAX(day) AS last FROM tx")
        accounts = [dict(r) for r in self.db.rows(
            "SELECT account, COUNT(*) AS n, MIN(day) AS first, MAX(day) AS last, "
            "(SELECT currency FROM tx t2 WHERE t2.account=tx.account GROUP BY currency ORDER BY COUNT(*) DESC LIMIT 1) AS currency "
            "FROM tx GROUP BY account ORDER BY n DESC")]
        return {
            "count": int(row["n"]), "first": row["first"], "last": row["last"], "accounts": accounts,
            "imports": int(self.db.value("SELECT COUNT(*) FROM imports", (), 0)),
            "layouts": int(self.db.value("SELECT COUNT(*) FROM layouts", (), 0)),
            "rules": int(self.db.value("SELECT COUNT(*) FROM rules", (), 0)),
            "budgets": self.budget_count(),
            "uncategorised": int(self.db.value("SELECT COUNT(*) FROM tx WHERE category='other'", (), 0)),
            "categories": {r["category"]: r["n"] for r in self.db.rows("SELECT category, COUNT(*) AS n FROM tx GROUP BY category")},
        }

    def recent_imports(self, limit: int = 5) -> List[Dict]:
        return [dict(r) for r in self.db.rows("SELECT * FROM imports ORDER BY id DESC LIMIT ?", (limit,))]

    def latest_day(self) -> Optional[dt.date]:
        value = self.db.value("SELECT MAX(day) FROM tx")
        return dt.date.fromisoformat(value) if value else None

    def months(self) -> List[str]:
        return [r["m"] for r in self.db.rows("SELECT DISTINCT substr(day,1,7) AS m FROM tx ORDER BY m DESC")]

    def categories_in_use(self) -> List[str]:
        return [r["category"] for r in self.db.rows("SELECT DISTINCT category FROM tx ORDER BY category")]
