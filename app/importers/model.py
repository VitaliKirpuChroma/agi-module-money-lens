"""What every importer gives back: the statement's rows, the account and
balances it names, and the layout it detected (so the next file from the
same bank is read the same way)."""

import datetime as dt
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Protocol, Tuple


@dataclass
class Row:
    day: dt.date
    cents: int
    description: str
    currency: str = ""
    balance: Optional[int] = None
    account: str = ""
    fitid: str = ""
    hint: str = ""


@dataclass
class Statement:
    format: str
    rows: List[Row] = field(default_factory=list)
    layout: Dict = field(default_factory=dict)
    signature: str = ""
    account: str = ""
    currency: str = ""
    balances: List[Tuple[str, dt.date, int, str]] = field(default_factory=list)
    unreadable: int = 0
    remembered: bool = False
    notes: List[str] = field(default_factory=list)


class LayoutMemory(Protocol):
    def layout(self, signature: str) -> Optional[Dict]: ...

    def remember_layout(self, signature: str, fmt: str, layout: Dict) -> None: ...


class NoMemory:
    def layout(self, signature: str) -> Optional[Dict]:
        return None

    def remember_layout(self, signature: str, fmt: str, layout: Dict) -> None:
        return None
