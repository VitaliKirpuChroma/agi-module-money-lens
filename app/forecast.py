"""Balance forecast for the next days: the known balance, every active
recurring payment and income on its expected dates, and the average daily
spending that is not recurring (from the last 90 days of data), with every
assumption written down. When the last balance is older than today, the
days in between are estimated the same way first."""

import datetime as dt
from typing import Dict, List, Optional, Sequence

from .amounts import money
from .ledger import Txn
from .recurring import Recurring


def forecast(txns: Sequence[Txn], recurring: Sequence[Recurring], *, today: dt.date, days: int, currency: str,
             start_balance: Optional[int], origin: dt.date, balance_note: str, excluded: Sequence[str],
             account: str = "") -> Dict:
    mine = [t for t in txns if t.currency == currency and (not account or t.account == account)]
    active = [r for r in recurring if r.active and r.currency == currency and (not account or r.account == account)]
    keys = {(r.account, r.merchant, r.cents > 0) for r in active}
    last_day = max((t.day for t in mine), default=today)
    first_day = min((t.day for t in mine), default=last_day)
    window_start = max(last_day - dt.timedelta(days=89), first_day)
    window_days = max(1, (last_day - window_start).days + 1)
    variable = sum(-t.cents for t in mine if window_start <= t.day <= last_day and t.cents < 0
                   and t.category not in excluded and (t.account, t.merchant, False) not in keys)
    daily = int(round(variable / window_days))
    origin = min(origin, today)
    start = origin + dt.timedelta(days=1)
    end = today + dt.timedelta(days=days + 1)
    events: List[Dict] = []
    for r in active:
        for due in r.due_dates(start, end):
            events.append({"date": due, "name": r.name, "cents": r.cents, "kind": r.kind, "cadence": r.cadence})
    events.sort(key=lambda e: e["date"])
    by_day: Dict[dt.date, int] = {}
    for e in events:
        by_day[e["date"]] = by_day.get(e["date"], 0) + e["cents"]
    balance = start_balance or 0
    series = [{"date": origin.isoformat(), "balance": balance}]
    today_balance = balance
    lowest = None
    day = start
    while day < end:
        balance += by_day.get(day, 0) - daily
        series.append({"date": day.isoformat(), "balance": balance})
        if day == today:
            today_balance = balance
        if day >= today and (lowest is None or balance < lowest[0]):
            lowest = (balance, day)
        day += dt.timedelta(days=1)
    if lowest is None or today_balance < lowest[0]:
        lowest = (today_balance, today)
    ahead = [e for e in events if e["date"] > today]
    recurring_in = sum(e["cents"] for e in ahead if e["cents"] > 0)
    recurring_out = -sum(e["cents"] for e in ahead if e["cents"] < 0)
    assumptions = [
        balance_note,
        f"{len(active)} active recurring payments and incomes repeat on their usual dates at their latest amount "
        f"(variable bills at their typical amount).",
        f"Other spending continues at {money(daily, currency)} a day, the average of the {window_days} days "
        f"{window_start.isoformat()} to {last_day.isoformat()} without recurring items and transfers.",
        "One-off income (refunds, sales, gifts) is not expected; transfers between your own accounts are left out.",
        f"Only {currency} transactions are counted" + (f", for account {account}." if account else "."),
    ]
    if origin < today:
        assumptions.append(f"Your statements end on {origin.isoformat()}; today's balance of "
                           f"{money(today_balance, currency)} is itself an estimate made the same way.")
    return {
        "currency": currency, "days": days, "start": today.isoformat(), "origin": origin.isoformat(),
        "start_balance": start_balance, "today_balance": today_balance, "end_balance": balance,
        "lowest": {"balance": lowest[0], "date": lowest[1].isoformat()}, "daily_spending": daily,
        "recurring_in": recurring_in, "recurring_out": recurring_out,
        "events": [{**e, "date": e["date"].isoformat()} for e in ahead], "series": series,
        "assumptions": [a for a in assumptions if a],
    }
