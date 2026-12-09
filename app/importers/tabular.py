"""Tables of transactions (CSV, TSV, a spreadsheet's first sheet): finds the
delimiter, the header row under any preamble, and which column is the date,
the description, the amount (or debit and credit, or an amount with a D/C
column), the currency, the balance and the account, in English, German,
French, Spanish, Italian, Dutch and Nordic exports, or by content when there
is no header; then the decimal mark and the day/month order from all rows."""

import csv
import hashlib
import io
import re
from collections import Counter
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from kit import ToolError

from ..amounts import detect_decimal, is_amount, parse_amount
from ..dates import detect_order, is_date, parse_date
from ..normalize import fold
from .model import LayoutMemory, Row, Statement

ROLES: List[Tuple[str, List[str]]] = [
    ("ignore", ["account name", "account holder", "kontoinhaber", "inhaber", "titular", "kontonummer iban",
                "glaubiger id", "glaeubiger id", "mandatsreferenz", "kundenreferenz", "sammlerreferenz", "bic",
                "swift", "fee", "fees", "exchange rate", "state", "status", "product", "card number",
                "original currency", "foreign currency"]),
    ("value_date", ["value date", "valuta", "valutadatum", "wertstellung", "date valeur", "fecha valor",
                    "data valuta", "valuedate", "valuteringsdag", "rentedatum"]),
    ("date", ["booking date", "transaction date", "posting date", "posted date", "completed date", "date",
              "datum", "buchungstag", "buchungsdatum", "fecha", "fecha operacion", "data", "data operazione",
              "date operation", "date de l operation", "dato", "bokforingsdag", "bokforingsdatum",
              "transaktionsdatum", "kirjauspaiva", "started date", "trans date", "post date", "day"]),
    ("indicator", ["debit credit", "credit debit", "dr cr", "cr dr", "soll haben", "s h", "af bij", "d c",
                   "cd indicator", "credit debit indicator", "debit credit indicator"]),
    ("balance", ["balance", "running balance", "saldo", "solde", "kontostand", "available balance",
                 "saldo nach buchung", "closing balance", "balans"]),
    ("debit", ["debit", "debits", "debit amount", "withdrawal", "withdrawals", "paid out", "money out", "out",
               "outgoing", "soll", "ausgang", "ausgaben", "debe", "cargo", "cargos", "dare", "uitgave",
               "af", "spent", "belastung", "debet"]),
    ("credit", ["credit", "credits", "credit amount", "deposit", "deposits", "paid in", "money in", "in",
                "incoming", "haben", "eingang", "einnahmen", "haber", "abono", "abonos", "avere", "bij",
                "received", "gutschrift", "kredit"]),
    ("currency", ["currency", "ccy", "curr", "wahrung", "waehrung", "devise", "moneda", "divisa", "waluta",
                  "mena", "valute"]),
    ("account", ["account", "account number", "auftragskonto", "konto", "compte", "cuenta", "rekening",
                 "account id", "own account", "tilinumero"]),
    ("amount", ["amount", "betrag", "montant", "importe", "importo", "bedrag", "summa", "belopp", "kwota",
                "castka", "osszeg", "umsatz", "transaction amount", "value", "sum", "belob", "maara"]),
    ("description", ["payee", "merchant", "counterparty", "counter party", "name", "beguenstigter",
                     "begunstigter", "zahlungspflichtiger", "empfaenger", "empfanger", "auftraggeber",
                     "beneficiary", "tegenpartij", "naam", "description", "descripcion", "descrizione",
                     "beschreibung", "details", "transaction details", "narrative", "particulars",
                     "verwendungszweck", "libelle", "concepto", "omschrijving", "causale", "memo", "purpose",
                     "mitteilung", "text", "reference", "buchungstext", "notes", "saaja", "mottagare",
                     "meddelande", "viesti", "tekst"]),
]
COUNTERPARTY = ("counter", "gegen", "payee", "benef", "empfang", "tegen", "zahlungspflicht", "partner",
                "recipient", "name")
CURRENCY = re.compile(r"^[A-Z]{3}$")
SIGNS = {"d": -1, "dr": -1, "db": -1, "dbit": -1, "debit": -1, "s": -1, "soll": -1, "af": -1, "-": -1,
         "c": 1, "cr": 1, "crdt": 1, "credit": 1, "h": 1, "haben": 1, "bij": 1, "+": 1}
NUMERIC_ROLES = ("amount", "debit", "credit", "balance")


def head(cell) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", fold(str(cell or ""))).split())


def role_of(cell) -> Optional[Tuple[str, Tuple[int, int]]]:
    h = head(cell)
    if not h or len(h) > 60:
        return None
    for role, names in ROLES:
        for rank, name in enumerate(names):
            if h == name or f" {name} " in f" {h} ":
                if role == "account" and any(w in h for w in COUNTERPARTY):
                    continue
                return role, (rank, 0 if h == name else 1)
    return None


def find_header(rows: Sequence[Sequence]) -> int:
    best, best_score = -1, 1
    for i, row in enumerate(rows[:40]):
        roles = [r[0] for r in (role_of(c) for c in row if isinstance(c, str)) if r]
        has_date = "date" in roles or "value_date" in roles
        has_money = any(r in roles for r in ("amount", "debit", "credit"))
        if has_date and has_money and len(roles) > best_score:
            best, best_score = i, len(roles)
    return best


def sniff_delimiter(text: str, name: str = "") -> str:
    lines = [line for line in text.splitlines() if line.strip()][:80]
    if not lines:
        raise ToolError("The file is empty.")
    best, best_score = ",", -1.0
    for delimiter in ([",", ";", "\t", "|"] if not name.lower().endswith(".tsv") else ["\t", ",", ";", "|"]):
        counts = [len(r) for r in csv.reader(lines, delimiter=delimiter)]
        multi = [c for c in counts if c > 1]
        if not multi:
            continue
        mode, freq = Counter(multi).most_common(1)[0]
        score = freq / len(counts) * min(mode, 20) ** 0.5
        if score > best_score:
            best, best_score = delimiter, score
    return best


def _filled(row: Sequence) -> int:
    return sum(1 for c in row if str(c if c is not None else "").strip())


def _ratio(values: List, test: Callable) -> float:
    values = [v for v in values if str(v if v is not None else "").strip()]
    return sum(1 for v in values if test(v)) / len(values) if values else 0.0


def _cell(row: Sequence, index: Optional[int]):
    if index is None or index >= len(row):
        return ""
    value = row[index]
    return value.strip() if isinstance(value, str) else ("" if value is None else value)


def detect(rows: List[List], header_at: int, base: Dict) -> Dict:
    body = [r for r in (rows[header_at + 1:] if header_at >= 0 else rows) if _filled(r) >= 2][:3000]
    if not body:
        raise ToolError("The file has no transaction rows under its header.")
    width = max(len(r) for r in body)

    def column(i: int) -> List:
        return [_cell(r, i) for r in body if str(_cell(r, i)).strip()]

    ranked: Dict[str, Tuple[Tuple[int, int], int]] = {}
    described: List[Tuple[Tuple[int, int], int]] = []
    if header_at >= 0:
        for i, cell in enumerate(rows[header_at]):
            found = role_of(cell)
            if not found:
                continue
            role, rank = found
            if role == "ignore":
                continue
            if role == "description":
                described.append((rank, i))
            elif role not in ranked or rank < ranked[role][0]:
                ranked[role] = (rank, i)
    pick: Dict[str, int] = {role: i for role, (_, i) in ranked.items()}
    if "date" not in pick and "value_date" in pick:
        pick["date"] = pick["value_date"]
    pick.pop("value_date", None)
    checks = {
        "date": lambda i: _ratio(column(i), is_date) >= 0.6,
        "currency": lambda i: _ratio(column(i), lambda v: bool(CURRENCY.match(str(v).strip().upper()))) >= 0.8,
        "indicator": lambda i: _ratio(column(i), lambda v: str(v).strip().lower() in SIGNS) >= 0.8,
        "account": lambda i: 0 < len(set(map(str, column(i)))) <= 3,
    }
    for role in NUMERIC_ROLES:
        checks[role] = lambda i: _ratio(column(i), is_amount) >= 0.6
    for role in list(pick):
        if not column(pick[role]) and role in ("debit", "credit"):
            continue
        if not checks[role](pick[role]):
            pick.pop(role)
    used = set(pick.values())
    if "date" not in pick:
        for i in range(width):
            if i not in used and _ratio(column(i), is_date) >= 0.8:
                pick["date"] = i
                used.add(i)
                break
    if not ({"amount", "debit", "credit"} & set(pick)):
        numeric = [i for i in range(width) if i not in used and column(i)
                   and _ratio(column(i), is_amount) >= 0.8 and _ratio(column(i), is_date) < 0.5
                   and _ratio(column(i), lambda v: isinstance(v, float) or bool(re.search(r"[.,]\d{1,2}\s*\D*$", str(v)))) >= 0.5]
        if numeric:
            signed = [i for i in numeric if any((parse_amount(v) or 0) < 0 for v in column(i))]
            pick["amount"] = (signed or numeric)[0]
            used.add(pick["amount"])
            rest = [i for i in numeric if i != pick["amount"]]
            if rest and "balance" not in pick:
                pick["balance"] = rest[-1]
                used.add(rest[-1])
    if "date" not in pick or not ({"amount", "debit", "credit"} & set(pick)):
        seen = [str(c) for c in rows[header_at]] if header_at >= 0 else []
        raise ToolError("Could not find the date and amount columns" +
                        (f" (the header is: {', '.join(seen)[:300]})" if seen else " (the file has no header row)") +
                        ". Export the statement as CSV with a header row, or as OFX, QIF or CAMT.053.")
    for role, test in (("currency", checks["currency"]), ("indicator", checks["indicator"])):
        if role not in pick and "amount" in pick:
            for i in range(width):
                if i not in used and column(i) and test(i):
                    pick[role] = i
                    used.add(i)
                    break
    descriptions = [i for _, i in sorted(described) if i not in used and column(i)][:4]
    if not descriptions:
        texts = [(sum(len(str(v)) for v in column(i)) / max(1, len(column(i))), i) for i in range(width)
                 if i not in used and column(i) and _ratio(column(i), is_amount) < 0.5 and _ratio(column(i), is_date) < 0.5]
        if texts:
            descriptions = [max(texts)[1]]
    delimiter = base.get("delimiter", "")
    money_values = [v for role in NUMERIC_ROLES if role in pick for v in column(pick[role])]
    decimal = detect_decimal(money_values, "," if delimiter == ";" else ".")
    hint = "MDY" if (delimiter == "," and decimal == ".") else "DMY"
    order = detect_order(column(pick["date"]), hint)
    layout = dict(base)
    layout.update({"header_row": header_at, "columns": pick, "description": descriptions,
                   "decimal": decimal, "date_order": order,
                   "headers": [str(c) for c in rows[header_at]][:40] if header_at >= 0 else []})
    return layout


def signature(base: Dict, rows: List[List], header_at: int) -> str:
    if header_at >= 0:
        shape = "|".join(head(c) for c in rows[header_at])
    else:
        widths = Counter(len(r) for r in rows if _filled(r) >= 2)
        shape = f"nohdr:{widths.most_common(1)[0][0] if widths else 0}"
    text = f"{base.get('format')}|{base.get('delimiter', '')}|{shape}"
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def convert(rows: List[List], layout: Dict) -> Tuple[List[Row], int]:
    cols = {k: int(v) for k, v in layout["columns"].items()}
    order, decimal = layout["date_order"], layout["decimal"]
    header_at = int(layout.get("header_row", -1))
    out: List[Row] = []
    unreadable = 0
    for raw in rows[header_at + 1:] if header_at >= 0 else rows:
        if _filled(raw) < 2:
            continue
        day = parse_date(_cell(raw, cols.get("date")), order)
        if day is None:
            unreadable += 1
            continue
        if "amount" in cols:
            cents = parse_amount(_cell(raw, cols["amount"]), decimal)
            if cents is not None and "indicator" in cols:
                sign = SIGNS.get(str(_cell(raw, cols["indicator"])).strip().lower())
                if sign:
                    cents = abs(cents) * sign
        else:
            credit = parse_amount(_cell(raw, cols.get("credit")), decimal)
            debit = parse_amount(_cell(raw, cols.get("debit")), decimal)
            cents = None if credit is None and debit is None else abs(credit or 0) - abs(debit or 0)
        if cents is None:
            unreadable += 1
            continue
        parts: List[str] = []
        for i in layout.get("description") or []:
            text = " ".join(str(_cell(raw, int(i))).split())
            if text and text not in parts:
                parts.append(text)
        currency = str(_cell(raw, cols.get("currency"))).strip().upper()
        out.append(Row(day=day, cents=cents, description=" - ".join(parts) or "(no description)",
                       currency=currency if CURRENCY.match(currency) else "",
                       balance=parse_amount(_cell(raw, cols.get("balance")), decimal) if "balance" in cols else None,
                       account=str(_cell(raw, cols.get("account"))) if "account" in cols else ""))
    return out, unreadable


def last_balance(rows: List[Row]) -> Optional[Row]:
    with_balance = [r for r in rows if r.balance is not None]
    if not with_balance:
        return None
    ascending = rows[0].day <= rows[-1].day
    return with_balance[-1] if ascending else with_balance[0]


def read_rows(rows: List[List], base: Dict, memory: LayoutMemory) -> Statement:
    rows = [[c.strip() if isinstance(c, str) else c for c in r] for r in rows]
    header_at = find_header(rows)
    sig = signature(base, rows, header_at)
    layout = memory.layout(sig)
    remembered = False
    parsed: Optional[Tuple[List[Row], int]] = None
    if layout:
        try:
            parsed = convert(rows, layout)
            remembered = len(parsed[0]) > 0 and parsed[1] <= len(parsed[0])
        except (KeyError, ValueError, TypeError):
            parsed = None
        if not remembered:
            layout, parsed = None, None
    if layout is None:
        layout = detect(rows, header_at, base)
        parsed = convert(rows, layout)
    found, unreadable = parsed
    if not found:
        raise ToolError("No transactions could be read from the file: every row lacked a date or an amount.")
    memory.remember_layout(sig, base["format"], layout)
    accounts = Counter(r.account for r in found if r.account)
    account = accounts.most_common(1)[0][0] if accounts else ""
    currencies = Counter(r.currency for r in found if r.currency)
    statement = Statement(format=base["format"], rows=found, layout=layout, signature=sig, account=account,
                          currency=currencies.most_common(1)[0][0] if currencies else "",
                          unreadable=unreadable, remembered=remembered)
    latest = last_balance(found)
    if latest:
        statement.balances.append((latest.account or account, latest.day, latest.balance, latest.currency))
    return statement


def read_csv(text: str, encoding: str, name: str, memory: LayoutMemory) -> Statement:
    delimiter = sniff_delimiter(text, name)
    rows = list(csv.reader(io.StringIO(text), delimiter=delimiter))
    fmt = "tsv" if delimiter == "\t" else "csv"
    return read_rows(rows, {"format": fmt, "encoding": encoding, "delimiter": delimiter}, memory)
