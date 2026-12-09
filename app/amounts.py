"""Money as whole cents: reading amounts in any bank's notation (1.234,56,
1,234.56, 1'234.56, (12.00), 12.00-, 12,00 DR, EUR 12.00), deciding which
decimal mark a whole column uses, and writing amounts back for people."""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Iterable, Optional, Tuple

MINUS = "−–‒‐"
SPACES = "    '’"
JUNK = re.compile(r"[^\d.,+\-()]")
SHAPE = re.compile(r"^[+-]?\d[\d.,]*$|^[+-]?[.,]\d+$")
SUFFIX = re.compile(r"\s*\b(DR|DB|CR|D|C)\.?\s*$")


def _prepare(value) -> Optional[Tuple[str, bool]]:
    text = str(value).strip()
    if not text:
        return None
    if re.search(r"\d\s*[/:]\s*\d", text):
        return None
    for ch in MINUS:
        text = text.replace(ch, "-")
    negative = False
    suffix = SUFFIX.search(text.upper())
    if suffix and re.search(r"\d", text[: suffix.start()]):
        negative = suffix.group(1) in ("DR", "DB", "D")
        text = text[: suffix.start()]
    text = JUNK.sub("", text)
    if text.startswith("(") and text.endswith(")"):
        negative, text = True, text[1:-1]
    if "(" in text or ")" in text:
        return None
    if text.endswith("-"):
        negative, text = True, text[:-1]
    if text.startswith("-"):
        negative, text = True, text[1:]
    elif text.startswith("+"):
        text = text[1:]
    if not SHAPE.match(text):
        return None
    return text, negative


def decimal_vote(text: str) -> Optional[str]:
    if "," in text and "." in text:
        return "," if text.rfind(",") > text.rfind(".") else "."
    if re.search(r",\d{1,2}$", text):
        return ","
    if re.search(r"\.\d{1,2}$", text):
        return "."
    if text.count(".") > 1:
        return ","
    if text.count(",") > 1:
        return "."
    return None


def detect_decimal(values: Iterable, hint: str = ".") -> str:
    votes = {",": 0, ".": 0}
    for value in values:
        if value is None or isinstance(value, (int, float)):
            continue
        prepared = _prepare(value)
        if prepared:
            vote = decimal_vote(prepared[0])
            if vote:
                votes[vote] += 1
    if votes[","] > votes["."]:
        return ","
    if votes["."] > votes[","]:
        return "."
    return hint


def parse_amount(value, decimal: Optional[str] = None) -> Optional[int]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return int((Decimal(str(value)) * 100).to_integral_value(ROUND_HALF_UP))
    prepared = _prepare(value)
    if not prepared:
        return None
    text, negative = prepared
    mark = decimal or decimal_vote(text) or "."
    if mark == ",":
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    if text.count(".") > 1:
        return None
    try:
        cents = int((Decimal(text) * 100).to_integral_value(ROUND_HALF_UP))
    except InvalidOperation:
        return None
    return -cents if negative else cents


def is_amount(value) -> bool:
    return parse_amount(value) is not None


def money(cents: int, currency: str = "", signed: bool = False) -> str:
    value = (cents or 0) / 100
    text = f"{value:+,.2f}" if signed else f"{value:,.2f}"
    return f"{text} {currency}".strip()


def to_cents(amount: float) -> int:
    return int((Decimal(str(amount)) * 100).to_integral_value(ROUND_HALF_UP))
