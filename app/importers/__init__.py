"""Reads any supported bank export (CSV/TSV, XLSX, OFX/QFX, QIF, CAMT.053)
from its bytes: the format is told by content first, then by name."""

from pathlib import Path

from kit import ToolError

from .camt import read_camt
from .decode import decode
from .model import LayoutMemory, NoMemory, Row, Statement
from .ofx import read_ofx
from .qif import read_qif
from .tabular import read_csv, read_rows
from .xlsx import read_xlsx

EXTENSIONS = (".csv", ".tsv", ".txt", ".xlsx", ".ofx", ".qfx", ".qif", ".xml", ".camt", ".053")
MAX_BYTES = 60 << 20

__all__ = ["EXTENSIONS", "LayoutMemory", "NoMemory", "Row", "Statement", "read_statement", "sniff"]


def sniff(name: str, data: bytes) -> str:
    lower = name.lower()
    head = data[:4096]
    if head.startswith(b"PK\x03\x04"):
        return "xlsx"
    if head.startswith(b"%PDF"):
        raise ToolError("PDF statements cannot be read. In your online banking, export the account as CSV, "
                        "Excel (.xlsx), OFX/QFX, QIF or CAMT.053 instead.")
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        raise ToolError("This is an old Excel .xls file. Open it and save it as .xlsx or CSV, then import that.")
    text = head.decode("utf-8", "ignore") if not head.startswith((b"\xff\xfe", b"\xfe\xff")) else head.decode("utf-16", "ignore")
    upper = text.upper()
    if "OFXHEADER" in upper or "<OFX>" in upper or lower.endswith((".ofx", ".qfx")):
        return "ofx"
    if "BKTOCSTMR" in upper or "CAMT.05" in text.lower():
        return "camt"
    stripped = text.lstrip("﻿ \r\n\t")
    if stripped.startswith("!") and ("TYPE:" in upper[:200] or "ACCOUNT" in upper[:200]) or lower.endswith(".qif"):
        return "qif"
    if stripped.startswith("<"):
        raise ToolError("This XML file is not an OFX or CAMT statement.")
    return "csv"


def read_statement(name: str, data: bytes, memory: LayoutMemory = None) -> Statement:
    memory = memory or NoMemory()
    if not data:
        raise ToolError(f"{name} is empty.")
    if len(data) > MAX_BYTES:
        raise ToolError(f"{name} is {len(data) >> 20} MB; bank statements over {MAX_BYTES >> 20} MB are not read.")
    kind = sniff(name, data)
    if kind == "xlsx":
        return read_rows(read_xlsx(data), {"format": "xlsx"}, memory)
    if kind == "camt":
        return read_camt(data)
    text, encoding = decode(data)
    if kind == "ofx":
        statement = read_ofx(text)
    elif kind == "qif":
        statement = read_qif(text, memory)
    else:
        statement = read_csv(text, encoding, Path(name).name, memory)
    statement.layout.setdefault("encoding", encoding)
    return statement
