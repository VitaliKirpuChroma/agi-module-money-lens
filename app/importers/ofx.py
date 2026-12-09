"""OFX and QFX statements, both the old SGML form (leaf tags left open) and
OFX 2 XML: every bank and card account in the file, its transactions with
their FITIDs, its currency and its ledger balance."""

import html
import re
from typing import Dict, List

from kit import ToolError

from ..amounts import parse_amount
from ..dates import parse_date
from .model import Row, Statement

BLOCK = re.compile(r"<(STMTRS|CCSTMTRS)>(.*?)(?:</\1>|(?=<(?:STMTRS|CCSTMTRS)>)|$)", re.S | re.I)
TRN = re.compile(r"<STMTTRN>(.*?)(?:</STMTTRN>|(?=<STMTTRN>)|(?=</BANKTRANLIST>))", re.S | re.I)
FIELD = re.compile(r"<([A-Z0-9.]+)>([^<\r\n]*)", re.I)


def _fields(block: str) -> Dict[str, str]:
    out: Dict[str, str] = {}
    for name, value in FIELD.findall(block):
        value = html.unescape(value.strip())
        if value and name.upper() not in out:
            out[name.upper()] = value
    return out


def _first(block: str, tag: str) -> str:
    m = re.search(rf"<{tag}>([^<\r\n]+)", block, re.I)
    return html.unescape(m.group(1).strip()) if m else ""


def read_ofx(text: str) -> Statement:
    start = text.upper().find("<OFX")
    if start < 0:
        raise ToolError("The file has an OFX header but no <OFX> body.")
    body = text[start:]
    blocks = [m.group(2) for m in BLOCK.finditer(body)] or [body]
    statement = Statement(format="ofx", layout={"format": "ofx"}, signature="ofx")
    for block in blocks:
        account = _first(block, "ACCTID")
        currency = _first(block, "CURDEF").upper()
        rows: List[Row] = []
        for m in TRN.finditer(block):
            f = _fields(m.group(1))
            day = parse_date((f.get("DTPOSTED") or f.get("DTUSER") or "")[:8], "DMY")
            cents = parse_amount(f.get("TRNAMT", ""))
            if day is None or cents is None:
                statement.unreadable += 1
                continue
            name, memo = f.get("NAME", "") or f.get("PAYEE", ""), f.get("MEMO", "")
            text_parts = [name] + ([memo] if memo and memo.lower() not in name.lower() else [])
            rows.append(Row(day=day, cents=cents, description=" - ".join(p for p in text_parts if p) or f.get("TRNTYPE", "OFX"),
                            currency=(f.get("CURSYM") or currency or "").upper(), account=account,
                            fitid=f.get("FITID", "")))
        statement.rows.extend(rows)
        statement.account = statement.account or account
        statement.currency = statement.currency or currency
        ledger = re.search(r"<LEDGERBAL>(.*?)(?:</LEDGERBAL>|<AVAILBAL>|$)", block, re.S | re.I)
        if ledger:
            f = _fields(ledger.group(1))
            day = parse_date(f.get("DTASOF", "")[:8])
            cents = parse_amount(f.get("BALAMT", ""))
            if day and cents is not None:
                statement.balances.append((account, day, cents, currency))
    if not statement.rows:
        raise ToolError("The OFX file has no transactions (no <STMTTRN> with a date and an amount).")
    return statement
