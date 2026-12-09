"""Recurring payments found in the history: the same merchant at a weekly,
fortnightly, monthly, quarterly or yearly rhythm (one missed payment
allowed) with similar amounts; for each, the next expected date, the
yearly cost, price changes of fixed-price ones, and whether an old,
never-changing subscription may be one the person forgot."""

import datetime as dt
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Tuple

from .dates import add_months
from .ledger import Txn
from .normalize import label

CADENCES = [
    ("weekly", 7.0, 5, 9, 52),
    ("fortnightly", 14.0, 12, 17, 26),
    ("monthly", 30.44, 26, 35, 12),
    ("quarterly", 91.3, 82, 100, 4),
    ("yearly", 365.25, 350, 380, 1),
]
SKIP = ("cash",)


@dataclass
class Recurring:
    merchant: str
    name: str
    account: str
    currency: str
    category: str
    kind: str
    cadence: str
    period_days: float
    per_year: int
    count: int
    first: dt.date
    last: dt.date
    cents: int
    typical: int
    next_due: dt.date
    yearly: int
    active: bool
    fixed: bool
    changes: List[Tuple[dt.date, int, int]] = field(default_factory=list)
    forgotten: bool = False
    anchor: int = 0
    ids: List[int] = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.account}|{self.merchant}|{'in' if self.cents > 0 else 'out'}|{self.cadence}"

    def as_dict(self) -> Dict:
        return {
            "merchant": self.merchant, "name": self.name, "account": self.account, "currency": self.currency,
            "category": self.category, "kind": self.kind, "cadence": self.cadence, "count": self.count,
            "first": self.first.isoformat(), "last": self.last.isoformat(), "amount": self.cents / 100,
            "next_due": self.next_due.isoformat(), "yearly": self.yearly / 100, "active": self.active,
            "fixed": self.fixed, "forgotten": self.forgotten,
            "changes": [{"date": d.isoformat(), "from": a / 100, "to": b / 100} for d, a, b in self.changes],
        }

    def due_dates(self, start: dt.date, end: dt.date) -> List[dt.date]:
        out: List[dt.date] = []
        due = self.next_due
        step = 0
        while due < end and step < 400:
            if due >= start:
                out.append(due)
            step += 1
            due = self._after(self.last, step + 1)
        return out

    def _after(self, day: dt.date, n: int) -> dt.date:
        anchor = self.anchor or day.day
        if self.cadence == "monthly":
            return add_months(day, n, anchor)
        if self.cadence == "quarterly":
            return add_months(day, 3 * n, anchor)
        if self.cadence == "yearly":
            return add_months(day, 12 * n, anchor)
        return day + dt.timedelta(days=round(self.period_days * n))


def _kind(category: str, cents: int, fixed: bool) -> str:
    if cents > 0:
        return "income" if category not in ("transfers", "savings") else "transfer"
    if category in ("transfers", "savings"):
        return "transfer"
    if category in ("subscriptions", "entertainment") or (category in ("other", "shopping") and fixed):
        return "subscription"
    return "bill"


def _anchor(items: List[Txn]) -> int:
    counts = Counter(t.day.day for t in items[-6:])
    best = max(counts.values())
    tied = [d for d, n in counts.items() if n == best]
    return max(tied) if max(tied) >= 28 else items[-1].day.day if items[-1].day.day in tied else max(tied)


def _check(items: List[Txn], today: dt.date) -> Optional[Recurring]:
    days: Dict[dt.date, Txn] = {}
    for t in items:
        days.setdefault(t.day, t)
    items = sorted(days.values(), key=lambda t: t.day)
    if len(items) < 2:
        return None
    gaps = [(b.day - a.day).days for a, b in zip(items, items[1:])]
    median_gap = statistics.median(gaps)
    cadence = next((c for c in CADENCES if c[2] <= median_gap <= c[3]), None)
    if cadence is None:
        return None
    name, period, low, high, per_year = cadence
    if len(items) < (2 if name == "yearly" else 3):
        return None
    on_beat = sum(1 for g in gaps if low <= g <= high or 2 * low <= g <= 2 * high)
    if on_beat < 0.75 * len(gaps):
        return None
    amounts = [abs(t.cents) for t in items]
    pairs = list(zip(amounts, amounts[1:]))
    jumps = sum(1 for a, b in pairs if max(a, b) > 1.35 * max(1, min(a, b)))
    if jumps > (1 if len(pairs) >= 3 else 0):
        return None
    fixed = sum(1 for a, b in pairs if a == b) >= 0.5 * len(pairs)
    changes: List[Tuple[dt.date, int, int]] = []
    if fixed:
        for i in range(1, len(amounts)):
            if amounts[i] != amounts[i - 1] and (i + 1 == len(amounts) or amounts[i + 1] == amounts[i]):
                changes.append((items[i].day, amounts[i - 1], amounts[i]))
    last = items[-1]
    typical = int(statistics.median(amounts))
    basis = amounts[-1] if fixed else typical
    sign = 1 if last.cents > 0 else -1
    rec = Recurring(
        merchant=last.merchant, name=label(last.merchant), account=last.account, currency=last.currency,
        category=last.category, kind=_kind(last.category, last.cents, fixed), cadence=name, period_days=period,
        per_year=per_year, count=len(items), first=items[0].day, last=last.day, cents=sign * basis,
        typical=sign * typical, next_due=last.day, yearly=basis * per_year,
        active=(today - last.day).days <= period * 1.5 + 3, fixed=fixed, changes=changes,
        anchor=_anchor(items),
        ids=[t.id for t in items])
    rec.next_due = rec._after(last.day, 1)
    span = (last.day - items[0].day).days
    rec.forgotten = (rec.kind == "subscription" and rec.active and fixed and not changes
                     and span >= (700 if name == "yearly" else 180))
    return rec


def _clusters(items: List[Txn]) -> List[List[Txn]]:
    ordered = sorted(items, key=lambda t: abs(t.cents))
    groups: List[List[Txn]] = [[ordered[0]]]
    for t in ordered[1:]:
        if abs(t.cents) > 1.25 * max(1, abs(groups[-1][-1].cents)):
            groups.append([t])
        else:
            groups[-1].append(t)
    return [sorted(g, key=lambda t: t.day) for g in groups]


def _thinned(items: List[Txn], today: dt.date) -> Optional[Recurring]:
    for name, _, low, _, _ in CADENCES:
        kept = [items[0]]
        for t in items[1:]:
            if (t.day - kept[-1].day).days >= low:
                kept.append(t)
        extra = len(items) - len(kept)
        if 0 < extra <= max(1, len(kept) // 4):
            found = _check(kept, today)
            if found and found.cadence == name:
                return found
    return None


def detect(txns: Iterable[Txn], today: dt.date) -> List[Recurring]:
    groups: Dict[Tuple, List[Txn]] = defaultdict(list)
    for t in txns:
        if t.category in SKIP or t.merchant in ("unknown", "") or t.cents == 0:
            continue
        groups[(t.account, t.merchant, t.cents > 0, t.currency)].append(t)
    found: List[Recurring] = []
    for items in groups.values():
        if len(items) < 2:
            continue
        items.sort(key=lambda t: t.day)
        whole = _check(items, today)
        if whole:
            found.append(whole)
            continue
        parts = [p for p in (_check(c, today) for c in _clusters(items) if len(c) >= 2) if p]
        if not parts:
            parts = [p for p in [_thinned(items, today)] if p]
        found.extend(parts)
    found.sort(key=lambda r: (not r.active, -r.yearly))
    return found
