"""Shared test setup: an app on a temp folder with a fixed today and a recording AGI, fixtures, and made-up histories."""

import datetime as dt
import tempfile
import unittest
from pathlib import Path

import main
from app.dates import add_months
from app.ledger import Txn
from kit import RecordingAgi
from kit.testing import Client, config

HERE = Path(__file__).resolve().parent.parent
FIXTURES = HERE / "tests" / "fixtures"
TODAY = dt.date(2026, 12, 10)


def fixture(name: str) -> Path:
    return FIXTURES / name


class AppCase(unittest.TestCase):
    currency = "EUR"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.agi = RecordingAgi()
        self.app = main.build(config(Path(self.tmp.name), HERE, home_currency=self.currency),
                              agi=self.agi, today=lambda: TODAY)
        self.lens = self.app.lens
        self.c = Client(self.app)

    def tearDown(self):
        self.app.lens.ledger.db.close()
        self.tmp.cleanup()

    def load(self, name: str, account: str = ""):
        return self.lens.import_path(str(fixture(name)), account)[0]


def txn(i: int, day: dt.date, cents: int, description: str, category: str = "other", merchant: str = "",
        account: str = "main", currency: str = "EUR") -> Txn:
    from app.normalize import merchant as key
    return Txn(i, account, day, cents, currency, description, merchant or key(description), category, "table")


def monthly(start: dt.date, n: int, cents, description: str, category: str, first_id: int = 1):
    amounts = cents if isinstance(cents, list) else [cents] * n
    return [txn(first_id + k, add_months(start, k, start.day), amounts[k], description, category) for k in range(n)]
