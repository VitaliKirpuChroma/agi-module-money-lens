"""Facts from transactions: a period's income, spending and net by
category against the period before, monthly trends, budget progress with
pace, and insights (biggest changes, unusual amounts by z-score, fees,
possible duplicate charges, price rises). Facts only, never advice."""

import datetime as dt
import statistics
from collections import defaultdict
from typing import Dict, Iterable, List, Sequence

from .ledger import Txn
from .periods import Period
from .recurring import Recurring

NOT_ADVICE = "These are facts from your own statements, not financial or investment advice."


def _in(txns: Iterable[Txn], period: Period, currency: str) -> List[Txn]:
    return [t for t in txns if period.contains(t.day) and t.currency == currency]


def totals(txns: Sequence[Txn], excluded: Sequence[str]) -> Dict:
    income = sum(t.cents for t in txns if t.category == "income")
    by_cat: Dict[str, int] = defaultdict(int)
    counts: Dict[str, int] = defaultdict(int)
    for t in txns:
        if t.category in excluded:
            continue
        by_cat[t.category] -= t.cents
        counts[t.category] += 1
    spending = sum(by_cat.values())
    return {"income": income, "spending": spending, "net": income - spending, "by_category": dict(by_cat),
            "counts": dict(counts), "count": len(txns)}


def summary(txns: Sequence[Txn], period: Period, before: Period, currency: str, excluded: Sequence[str],
            labels) -> Dict:
    now = totals(_in(txns, period, currency), excluded)
    prev = totals(_in(txns, before, currency), excluded)
    others: Dict[str, int] = defaultdict(int)
    for t in txns:
        if period.contains(t.day) and t.currency != currency:
            others[t.currency] += t.cents
    rows = []
    for category in sorted(set(now["by_category"]) | set(prev["by_category"]),
                           key=lambda c: -abs(now["by_category"].get(c, 0))):
        spent, was = now["by_category"].get(category, 0), prev["by_category"].get(category, 0)
        if spent == 0 and was == 0:
            continue
        rows.append({
            "category": category, "label": labels(category), "spent": spent, "previous": was, "change": spent - was,
            "change_pct": round(100 * (spent - was) / abs(was)) if was else None,
            "share": round(100 * spent / now["spending"]) if now["spending"] > 0 and spent > 0 else 0,
            "count": now["counts"].get(category, 0),
        })
    rate = round(100 * now["net"] / now["income"]) if now["income"] > 0 else None
    return {
        "period": {"label": period.label, "start": period.start.isoformat(), "last": period.last.isoformat()},
        "previous_period": {"label": before.label, "start": before.start.isoformat(), "last": before.last.isoformat()},
        "currency": currency, "income": now["income"], "spending": now["spending"], "net": now["net"],
        "savings_rate": rate, "count": now["count"],
        "previous": {"income": prev["income"], "spending": prev["spending"], "net": prev["net"]},
        "categories": rows, "other_currencies": dict(others),
    }


def trend(txns: Sequence[Txn], periods: Sequence[Period], currency: str, excluded: Sequence[str]) -> List[Dict]:
    out = []
    for p in periods:
        t = totals(_in(txns, p, currency), excluded)
        out.append({"label": p.label, "income": t["income"], "spending": t["spending"], "net": t["net"]})
    return out


def budget_progress(txns: Sequence[Txn], period: Period, budgets: Dict[str, int], currency: str,
                    today: dt.date, excluded: Sequence[str], labels) -> List[Dict]:
    spent = totals(_in(txns, period, currency), excluded)["by_category"]
    elapsed = 1.0
    if period.contains(today):
        elapsed = max(1, (today - period.start).days + 1) / period.days
    rows = []
    for category, limit in sorted(budgets.items()):
        used = max(0, spent.get(category, 0))
        projected = int(used / elapsed) if elapsed > 0 else used
        if used > limit:
            status = "over"
        elif elapsed < 1 and projected > limit:
            status = "over pace"
        elif used >= 0.8 * limit:
            status = "close"
        else:
            status = "on track"
        rows.append({"category": category, "label": labels(category), "budget": limit, "spent": used,
                     "left": limit - used, "used_pct": round(100 * used / limit) if limit else 0,
                     "projected": projected, "status": status})
    return rows


def unusual(txns: Sequence[Txn], period: Period, currency: str, z_limit: float = 3.0) -> List[Dict]:
    history: Dict[str, List[int]] = defaultdict(list)
    start = period.start - dt.timedelta(days=365)
    for t in txns:
        if t.cents < 0 and t.currency == currency and start <= t.day < period.end:
            history[t.category].append(-t.cents)
    out = []
    for t in txns:
        if t.cents >= 0 or t.currency != currency or not period.contains(t.day):
            continue
        sample = list(history[t.category])
        sample.remove(-t.cents)
        if len(sample) < 6:
            continue
        mean = statistics.fmean(sample)
        spread = statistics.pstdev(sample)
        if spread <= 0:
            continue
        z = (-t.cents - mean) / spread
        if z >= z_limit and -t.cents >= 2000:
            out.append({"id": t.id, "date": t.day.isoformat(), "amount": t.cents, "description": t.description,
                        "category": t.category, "z": round(z, 1), "typical": int(mean)})
    return sorted(out, key=lambda r: -r["z"])


def duplicates(txns: Sequence[Txn], period: Period, currency: str, window: int = 3) -> List[Dict]:
    out = []
    spend = sorted((t for t in txns if t.cents < 0 and t.currency == currency and period.contains(t.day)
                    and t.category not in ("transfers", "savings", "cash")), key=lambda t: (t.merchant, t.cents, t.day))
    for a, b in zip(spend, spend[1:]):
        if a.merchant == b.merchant and a.cents == b.cents and a.account == b.account and (b.day - a.day).days <= window:
            out.append({"ids": [a.id, b.id], "dates": [a.day.isoformat(), b.day.isoformat()], "amount": a.cents,
                        "description": b.description})
    return out


def insights(txns: Sequence[Txn], period: Period, before: Period, currency: str, excluded: Sequence[str],
             labels, recurring: Sequence[Recurring]) -> Dict:
    s = summary(txns, period, before, currency, excluded, labels)
    changes = sorted((r for r in s["categories"] if r["previous"] or r["spent"]), key=lambda r: -abs(r["change"]))[:5]
    fees = [t for t in txns if t.category == "fees" and period.contains(t.day) and t.currency == currency]
    rises = [(r, d, a, b) for r in recurring for d, a, b in r.changes if b > a and d >= period.start - dt.timedelta(days=90)
             and d < period.end]
    return {
        "summary": s,
        "changes": [c for c in changes if c["change"]],
        "unusual": unusual(txns, period, currency)[:8],
        "fees": {"total": -sum(t.cents for t in fees), "count": len(fees),
                 "items": [{"date": t.day.isoformat(), "amount": t.cents, "description": t.description} for t in fees[:10]]},
        "duplicates": duplicates(txns, period, currency)[:8],
        "price_rises": [{"name": r.name, "date": d.isoformat(), "from": a, "to": b, "yearly_extra": (b - a) * r.per_year}
                        for r, d, a, b in rises],
        "forgotten": [r.as_dict() for r in recurring if r.forgotten][:8],
        "uncategorised": sum(1 for t in txns if t.category == "other" and period.contains(t.day)),
    }


def main_currency(txns: Sequence[Txn], home: str) -> str:
    counts: Dict[str, int] = defaultdict(int)
    for t in txns:
        counts[t.currency] += 1
    if not counts or counts.get(home):
        return home
    return max(counts, key=counts.get)
