"""QIF (Quicken Interchange Format) bank and card exports: records ended by
^, D/T/U/P/M/N/L fields, the account named in an !Account block, the
category Quicken gave (used as a hint), and the date order and decimal mark
decided from every record."""

from kit import ToolError

from ..amounts import detect_decimal, parse_amount
from ..dates import detect_order, parse_date
from ..normalize import slug
from .model import LayoutMemory, Row, Statement

SKIP_TYPES = ("invst", "memorized", "class", "cat", "prices", "security")


def _records(text: str):
    kind, account, in_account, record = "bank", "", False, {}
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("!"):
            head = line[1:].lower()
            if head.startswith("account"):
                in_account = True
            elif head.startswith("type:"):
                kind = head[5:].strip()
                in_account = False
            elif head.startswith("option") or head.startswith("clear"):
                continue
            record = {}
            continue
        code, value = line[0], line[1:].strip()
        if code == "^":
            if in_account:
                in_account = False
            elif record and not kind.startswith(SKIP_TYPES):
                yield account, record
            record = {}
            continue
        if in_account:
            if code == "N":
                account = value
            continue
        if code in "DTUPMNL" and code not in record:
            record[code] = value
    if record and not in_account and not kind.startswith(SKIP_TYPES):
        yield account, record


def read_qif(text: str, memory: LayoutMemory) -> Statement:
    records = list(_records(text))
    if not records:
        raise ToolError("The QIF file has no bank or card transactions (investment QIF is not read).")
    signature = "qif"
    layout = memory.layout(signature) or {}
    dates = [r.get("D", "") for _, r in records]
    amounts = [r.get("T") or r.get("U") or "" for _, r in records]
    order = detect_order(dates, layout.get("date_order", "MDY"))
    decimal = detect_decimal(amounts, layout.get("decimal", "."))
    layout = {"format": "qif", "date_order": order, "decimal": decimal}
    statement = Statement(format="qif", layout=layout, signature=signature)
    for account, record in records:
        day = parse_date(record.get("D", ""), order)
        cents = parse_amount(record.get("T") or record.get("U") or "", decimal)
        if day is None or cents is None:
            statement.unreadable += 1
            continue
        payee, memo = record.get("P", ""), record.get("M", "")
        category = record.get("L", "")
        hint = "transfers" if category.startswith("[") else slug(category.split(":")[0]) if category else ""
        statement.rows.append(Row(day=day, cents=cents, account=account, hint=hint,
                                  description=" - ".join(p for p in (payee, memo) if p) or "(no description)"))
        statement.account = statement.account or account
    if not statement.rows:
        raise ToolError("No QIF record had both a date (D) and an amount (T).")
    statement.remembered = bool(memory.layout(signature))
    memory.remember_layout(signature, "qif", layout)
    return statement
