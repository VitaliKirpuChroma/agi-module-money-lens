"""Periods people ask about ("latest", "this_month", "2026-11", "2026",
"last_90_days", "2026-01-01..2026-03-31"), with budget months that start on
the person's payday, and the period before each one for comparisons."""

import datetime as dt
import re
from dataclasses import dataclass
from typing import Optional

from kit import ToolError

from .dates import add_months

HELP = ("Use latest, this_month, last_month, YYYY-MM, YYYY, last_N_days (like last_90_days) "
        "or FROM..TO (like 2026-01-01..2026-03-31).")


@dataclass(frozen=True)
class Period:
    start: dt.date
    end: dt.date
    label: str
    kind: str

    @property
    def last(self) -> dt.date:
        return self.end - dt.timedelta(days=1)

    @property
    def days(self) -> int:
        return (self.end - self.start).days

    def contains(self, day: dt.date) -> bool:
        return self.start <= day < self.end

    def describe(self) -> str:
        return f"{self.label} ({self.start.isoformat()} to {self.last.isoformat()})"


def month_of(day: dt.date, start_day: int = 1) -> Period:
    start_day = max(1, min(28, start_day))
    start = dt.date(day.year, day.month, start_day)
    if day < start:
        start = add_months(start, -1, start_day)
    return month(start.year, start.month, start_day)


def month(year: int, number: int, start_day: int = 1) -> Period:
    start_day = max(1, min(28, start_day))
    start = dt.date(year, number, start_day)
    return Period(start, add_months(start, 1, start_day), f"{year:04d}-{number:02d}", "month")


def resolve(text: str, today: dt.date, latest: Optional[dt.date], start_day: int = 1) -> Period:
    spec = (text or "latest").strip().lower().replace(" ", "_")
    if spec in ("latest", "last_data", ""):
        return month_of(latest or today, start_day)
    if spec in ("this_month", "current", "current_month", "month"):
        return month_of(today, start_day)
    if spec in ("last_month", "previous", "previous_month"):
        return previous(month_of(today, start_day), start_day)
    if spec in ("this_year", "year"):
        return Period(dt.date(today.year, 1, 1), dt.date(today.year + 1, 1, 1), str(today.year), "year")
    if spec == "last_year":
        return Period(dt.date(today.year - 1, 1, 1), dt.date(today.year, 1, 1), str(today.year - 1), "year")
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", spec)
    if m and 1 <= int(m.group(2)) <= 12:
        return month(int(m.group(1)), int(m.group(2)), start_day)
    m = re.fullmatch(r"(\d{4})", spec)
    if m:
        year = int(m.group(1))
        return Period(dt.date(year, 1, 1), dt.date(year + 1, 1, 1), str(year), "year")
    m = re.fullmatch(r"last_(\d{1,4})_?days?", spec)
    if m:
        end = (latest or today) + dt.timedelta(days=1)
        n = max(1, int(m.group(1)))
        return Period(end - dt.timedelta(days=n), end, f"last {n} days", "range")
    m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\.\.|_to_|/)(\d{4}-\d{2}-\d{2})", spec)
    if m:
        try:
            a, b = dt.date.fromisoformat(m.group(1)), dt.date.fromisoformat(m.group(2))
        except ValueError:
            raise ToolError(f"'{text}' has a date that does not exist. {HELP}") from None
        if b < a:
            a, b = b, a
        return Period(a, b + dt.timedelta(days=1), f"{a.isoformat()}..{b.isoformat()}", "range")
    raise ToolError(f"'{text}' is not a period I know. {HELP}")


def previous(period: Period, start_day: int = 1) -> Period:
    if period.kind == "month":
        start = add_months(period.start, -1, max(1, min(28, start_day)))
        return month(start.year, start.month, start_day)
    if period.kind == "year":
        year = period.start.year - 1
        return Period(dt.date(year, 1, 1), dt.date(year + 1, 1, 1), str(year), "year")
    span = period.end - period.start
    return Period(period.start - span, period.start, "the period before", "range")
