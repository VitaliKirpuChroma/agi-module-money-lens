"""ISO 20022 statements (CAMT.053, and the CAMT.052/054 reports that share
its shape): each account's IBAN, its booked entries with sign, booking
date, counterparty and remittance text, and its closing balance."""

from typing import List, Optional

import xml.etree.ElementTree as ET

from kit import ToolError

from ..amounts import parse_amount
from ..dates import parse_date
from .model import Row, Statement


def _strip(root) -> None:
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.rsplit("}", 1)[1]


def _date(el) -> Optional[object]:
    if el is None:
        return None
    text = el.findtext("Dt") or (el.findtext("DtTm") or "")[:10]
    return parse_date(text) if text else None


def _party(entry, debit: bool) -> str:
    role = "Cdtr" if debit else "Dbtr"
    for tx in entry.iter("TxDtls"):
        party = tx.find(f"RltdPties/{role}")
        if party is not None:
            name = party.findtext("Nm") or party.findtext("Pty/Nm")
            if name:
                return name.strip()
    return ""


def read_camt(data: bytes) -> Statement:
    if b"<!ENTITY" in data[:8192]:
        raise ToolError("The XML file declares entities; it is not a normal bank statement.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ToolError(f"The CAMT file is not well-formed XML: {e}.") from None
    _strip(root)
    statement = Statement(format="camt", layout={"format": "camt"}, signature="camt")
    pending = 0
    for stmt in (el for el in root.iter() if el.tag in ("Stmt", "Rpt", "Ntfctn")):
        account = (stmt.findtext("Acct/Id/IBAN") or stmt.findtext("Acct/Id/Othr/Id") or "").strip()
        currency = (stmt.findtext("Acct/Ccy") or "").strip().upper()
        closing = None
        for bal in stmt.findall("Bal"):
            code = bal.findtext("Tp/CdOrPrtry/Cd") or ""
            amt = bal.find("Amt")
            cents = parse_amount(amt.text if amt is not None else "", ".")
            day = _date(bal.find("Dt"))
            if cents is None or day is None:
                continue
            if bal.findtext("CdtDbtInd") == "DBIT":
                cents = -cents
            if code == "CLBD" or (code == "CLAV" and closing is None):
                closing = (account, day, cents, currency or (amt.get("Ccy") or "").upper())
        if closing:
            statement.balances.append(closing)
        rows: List[Row] = []
        for entry in stmt.findall("Ntry"):
            status = (entry.findtext("Sts/Cd") or entry.findtext("Sts") or "BOOK").strip().upper()
            if status in ("PDNG", "INFO", "FUTR"):
                pending += 1
                continue
            amt = entry.find("Amt")
            cents = parse_amount(amt.text if amt is not None else "", ".")
            day = _date(entry.find("BookgDt")) or _date(entry.find("ValDt"))
            if cents is None or day is None:
                statement.unreadable += 1
                continue
            debit = entry.findtext("CdtDbtInd") == "DBIT"
            if (entry.findtext("RvslInd") or "").lower() == "true":
                debit = not debit
            texts = [" ".join(t.text.split()) for t in entry.iter("Ustrd") if t.text and t.text.strip()]
            extra = (entry.findtext("AddtlNtryInf") or "").strip()
            parts = [_party(entry, debit)] + texts[:2] + ([extra] if extra and not texts else [])
            description = " - ".join(p for p in parts if p) or (entry.findtext("BkTxCd/Prtry/Cd") or "CAMT entry")
            rows.append(Row(day=day, cents=-cents if debit else cents, description=description,
                            currency=((amt.get("Ccy") if amt is not None else "") or currency).upper(),
                            account=account, fitid=(entry.findtext("AcctSvcrRef") or entry.findtext("NtryRef") or "").strip()))
        statement.rows.extend(rows)
        statement.account = statement.account or account
        statement.currency = statement.currency or currency
    if pending:
        statement.notes.append(f"{pending} pending entries were left out (only booked ones count)")
    if not statement.rows:
        raise ToolError("The CAMT file has no booked entries (<Ntry> with an amount and a booking date).")
    return statement
