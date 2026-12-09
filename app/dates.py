"""Dates as banks write them: ISO, compact (20261203), numeric with any
separator and 2- or 4-digit years, QIF's 12/31'26, month names in several
languages, Excel date cells; the day/month order of a whole column is
decided by scanning every row, then by which order keeps the rows sorted."""

import datetime as dt
import re
import unicodedata
from typing import Iterable, List, Optional, Tuple

MONTHS = {}
for number, names in enumerate([
    "jan january januar janvier janv enero ene gennaio gen januari tammikuu stycznia sty",
    "feb february februar fevrier fev febrero febbraio februari helmikuu lut",
    "mar march marz maerz mrz mars marzo maart maaliskuu",
    "apr april avril abril aprile huhtikuu kwi",
    "may mai mayo maggio mag mei toukokuu maj",
    "jun june juni juin junio giugno giu kesakuu cze",
    "jul july juli juillet juil julio luglio lug heinakuu lip",
    "aug august aout agosto ago augustus elokuu sie",
    "sep sept september septembre septiembre settembre set syyskuu wrz",
    "oct october oktober octobre octubre ottobre ott okt lokakuu paz",
    "nov november novembre noviembre marraskuu lis",
    "dec december dezember decembre diciembre dicembre dic dez joulukuu gru",
], start=1):
    for name in names.split():
        MONTHS[name] = number

ISO = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
COMPACT = re.compile(r"^(\d{4})(\d{2})(\d{2})(?:\d{4,6}(?:\.\d+)?)?(?:\[.*\])?$")
NUMERIC = re.compile(r"^(\d{1,4})\s*[./\-]\s*(\d{1,2})\s*[./\-']\s*(\d{2,4})(?!\d)")
NAMED_DMY = re.compile(r"^(\d{1,2})\.?[\s\-./]*([^\W\d_]{3,})\.?[\s\-./,]*(\d{2,4})(?!\d)")
NAMED_MDY = re.compile(r"^([^\W\d_]{3,})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{2,4})(?!\d)")
WEEKDAY = re.compile(r"^[^\W\d_]{2,10}\.?,\s*(?=\d)")


def _fold(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).lower()


def _year(text: str) -> int:
    year = int(text)
    if year < 100:
        year += 2000 if year < 70 else 1900
    return year


def _valid(y: int, m: int, d: int) -> Optional[dt.date]:
    try:
        return dt.date(y, m, d)
    except ValueError:
        return None


def split_date(value) -> Optional[Tuple]:
    if isinstance(value, dt.datetime):
        return ("fixed", value.date())
    if isinstance(value, dt.date):
        return ("fixed", value)
    if value is None or isinstance(value, (int, float)):
        return None
    text = WEEKDAY.sub("", str(value).strip())
    if not text or len(text) > 40:
        return None
    m = ISO.match(text)
    if m:
        day = _valid(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return ("fixed", day) if day else None
    m = COMPACT.match(text)
    if m:
        day = _valid(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return ("fixed", day) if day else None
    m = NUMERIC.match(text)
    if m:
        a, b, c = m.groups()
        if len(a) == 4:
            day = _valid(int(a), int(b), int(c))
            return ("fixed", day) if day else None
        if len(a) == 3:
            return None
        return ("num", int(a), int(b), _year(c))
    m = NAMED_DMY.match(text)
    if m and _month(m.group(2)):
        day = _valid(_year(m.group(3)), _month(m.group(2)), int(m.group(1)))
        return ("fixed", day) if day else None
    m = NAMED_MDY.match(text)
    if m and _month(m.group(1)):
        day = _valid(_year(m.group(3)), _month(m.group(1)), int(m.group(2)))
        return ("fixed", day) if day else None
    return None


def _month(name: str) -> Optional[int]:
    folded = _fold(name).rstrip(".")
    return MONTHS.get(folded) or MONTHS.get(folded[:4]) or MONTHS.get(folded[:3])


def is_date(value) -> bool:
    return split_date(value) is not None


def _resolve(parts: Tuple, order: str) -> Optional[dt.date]:
    if parts[0] == "fixed":
        return parts[1]
    _, a, b, year = parts
    return _valid(year, b, a) if order == "DMY" else _valid(year, a, b)


def parse_date(value, order: str = "DMY") -> Optional[dt.date]:
    parts = split_date(value)
    return _resolve(parts, order) if parts else None


def _sortedness(days: List[dt.date]) -> float:
    up = sum(1 for x, y in zip(days, days[1:]) if y > x)
    down = sum(1 for x, y in zip(days, days[1:]) if y < x)
    return max(up, down) / (up + down) if up + down else 1.0


def detect_order(values: Iterable, hint: str = "DMY") -> str:
    parts = [p for p in (split_date(v) for v in values) if p and p[0] == "num"]
    if not parts:
        return hint
    dmy = [_resolve(p, "DMY") for p in parts]
    mdy = [_resolve(p, "MDY") for p in parts]
    dmy_ok, mdy_ok = sum(d is not None for d in dmy), sum(d is not None for d in mdy)
    if dmy_ok != mdy_ok:
        return "DMY" if dmy_ok > mdy_ok else "MDY"
    a, b = _sortedness([d for d in dmy if d]), _sortedness([d for d in mdy if d])
    if abs(a - b) > 0.05:
        return "DMY" if a > b else "MDY"
    return hint


def add_months(day: dt.date, months: int, anchor: int = 0) -> dt.date:
    total = day.year * 12 + day.month - 1 + months
    year, month = divmod(total, 12)
    month += 1
    want = anchor or day.day
    for d in range(want, 27, -1):
        found = _valid(year, month, d)
        if found:
            return found
    return dt.date(year, month, min(want, 28))


def excel_serial(serial: float, date1904: bool = False) -> dt.date:
    base = dt.date(1904, 1, 1) if date1904 else dt.date(1899, 12, 30)
    return base + dt.timedelta(days=int(serial))
