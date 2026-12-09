"""Every tool over MCP, as the agent calls it: the happy path and a bad input, and the checks the tool list must pass."""

import json
import unittest
from pathlib import Path

from kit.testing import tool_problems

from tests.helpers import AppCase, fixture

NAMES = ["import_statement", "get_summary", "search_transactions", "categorize_transactions", "list_subscriptions",
         "set_budget", "get_budgets", "forecast_balance", "find_insights", "export_report", "get_status"]


class Definitions(AppCase):
    def test_tool_list(self):
        self.assertEqual([t["name"] for t in self.c.rpc("tools/list")["tools"]], NAMES)
        self.assertEqual(tool_problems(self.app), [])
        self.assertLess(len(json.dumps(self.app.tools.definitions())), 14000)
        reading = {t.name for t in self.app.tools if t.read_only}
        self.assertEqual(reading, {"get_summary", "search_transactions", "list_subscriptions", "get_budgets",
                                   "forecast_balance", "find_insights", "get_status"})
        self.assertFalse(any(t.destructive or t.open_world for t in self.app.tools))


class Empty(AppCase):
    def test_reading_tools_say_to_import_first(self):
        self.assertIn("no transactions yet", self.c.text("get_status"))
        for name in ("get_summary", "search_transactions", "list_subscriptions", "forecast_balance", "find_insights",
                     "export_report"):
            self.assertIn("import_statement", self.c.error(name), name)


class Tools(AppCase):
    currency = "USD"

    def setUp(self):
        super().setUp()
        self.c.text("import_statement", {"path": str(fixture("us_checking.csv"))})

    def test_import_statement(self):
        text = self.c.text("import_statement", {"path": str(fixture("bank_sgml.ofx")), "account": "Checking"})
        self.assertIn("3 new transactions, 0 already known", text)
        self.assertIn("account Checking", text)
        folder = self.c.text("import_statement", {"path": str(fixture("."))})
        self.assertIn("de_sparkasse.csv: 11 new transactions", folder)
        self.assertIn("us_checking.csv: 0 new transactions, 21 already known", folder)
        self.assertIn("There is no file or folder", self.c.error("import_statement", {"path": "C:/nope/missing.csv"}))
        self.assertIn("'path' is required", self.c.error("import_statement", {}))

    def test_get_summary(self):
        text = self.c.text("get_summary", {"period": "2026-11"})
        self.assertIn("income 3,200.00, spending 1,694.28", text)
        self.assertIn("Rent & mortgage | 1,450.00 | 86%", text)
        self.assertIn("not a period", self.c.error("get_summary", {"period": "someday"}))

    def test_search_transactions(self):
        text = self.c.text("search_transactions", {"text": "netflix", "sort": "largest"})
        self.assertIn("3 transactions match, together -48.97", text)
        self.assertLess(text.index("-17.99"), text.index("-15.49"))
        page = self.c.text("search_transactions", {"limit": 5})
        self.assertIn("Pass offset=5", page)
        self.assertIn("No transactions match", self.c.text("search_transactions", {"min_amount": 99999}))
        self.assertIn("must be one of", self.c.error("search_transactions", {"direction": "sideways"}))

    def test_categorize_transactions(self):
        text = self.c.text("categorize_transactions", {"category": "Coffee", "match": "starbucks"})
        self.assertIn("1 transactions are now Coffee", text)
        self.assertIn("Rule remembered", text)
        ids = [t.id for t in self.lens.ledger.txns() if "SHELL" in t.description]
        self.assertIn("1 transactions are now", self.c.text("categorize_transactions", {"category": "transport", "ids": ids}))
        self.assertIn("Give match", self.c.error("categorize_transactions", {"category": "fees"}))
        self.assertIn("no words left", self.c.error("categorize_transactions", {"category": "fees", "match": "1234"}))

    def test_list_subscriptions(self):
        text = self.c.text("list_subscriptions")
        self.assertIn("Netflix | subscription | monthly | 17.99 USD | 215.88 | 2026-12-14 | up 15.49->17.99", text)
        self.assertIn("Rent | bill", text)
        self.assertIn("Acme Corp | income", self.c.text("list_subscriptions", {"show": "all"}))
        self.assertIn("must be one of", self.c.error("list_subscriptions", {"show": "nothing"}))

    def test_budgets(self):
        self.assertIn("Budget for Groceries: 150.00 USD every month", self.c.text("set_budget", {"category": "groceries", "amount": 150}))
        text = self.c.text("get_budgets", {"month": "2026-11"})
        self.assertIn("Groceries | 150.00 | 91.20 | +58.80 | 61%", text)
        self.assertIn("not spending", self.c.error("set_budget", {"category": "income", "amount": 10}))
        self.assertIn("at least 0", self.c.error("set_budget", {"category": "groceries", "amount": -5}))
        self.assertIn("Removed", self.c.text("set_budget", {"category": "groceries", "amount": 0}))
        self.assertIn("No budgets", self.c.text("get_budgets"))

    def test_forecast_balance(self):
        text = self.c.text("forecast_balance", {"days": 30})
        self.assertIn("Assumptions:", text)
        self.assertIn("last balance in your statements: 5,618.19 USD", text)
        self.assertIn("not financial advice", text)
        given = self.c.text("forecast_balance", {"days": 30, "start_balance": 1000})
        self.assertIn("from 1,000.00 USD today", given)
        self.assertIn("at most 365", self.c.error("forecast_balance", {"days": 900}))

    def test_find_insights(self):
        text = self.c.text("find_insights", {"period": "2026-11"})
        self.assertIn("Price rise: Netflix 15.49 USD to 17.99 USD", text)
        self.assertIn("not financial or investment advice", text)
        self.assertIn("not a period", self.c.error("find_insights", {"period": "2026-13"}))

    def test_export_report(self):
        result = self.c.call("export_report", {"period": "2026-11"})
        text = result["content"][0]["text"]
        html = Path(text.split("- ")[1].splitlines()[0].strip())
        self.assertTrue(html.is_file())
        page = html.read_text(encoding="utf-8")
        self.assertIn("Money report 2026-11", page)
        self.assertIn("<svg", page)
        self.assertNotIn("http", page.replace("http://www.w3.org", ""))
        csv_file = html.with_name("money-lens-2026-11-transactions.csv")
        self.assertEqual(len(csv_file.read_text(encoding="utf-8-sig").splitlines()), 8)
        self.assertIn("not a period", self.c.error("export_report", {"period": "soon"}))

    def test_get_status(self):
        text = self.c.text("get_status")
        self.assertIn("21 transactions from 2026-09-01 to 2026-11-25", text)
        self.assertIn("Layouts remembered: 1", text)
        self.assertIn("is not a parameter", self.c.error("get_status", {"verbose": True}))


if __name__ == "__main__":
    unittest.main()
