"""The page and its routes: the shell and assets, importing posted bytes, the dashboard data, inline category edits, budgets and the other views."""

import http.client
import unittest

from kit.testing import KEY, live

from tests.helpers import AppCase, fixture


class Page(AppCase):
    def test_shell_and_assets(self):
        with live(self.app) as url:
            conn = http.client.HTTPConnection(url[7:], timeout=5)
            for path in ("/ui/", "/ui/static/app.js", "/ui/static/app.css", "/ui/kit/kit.js"):
                conn.request("GET", path, headers={"Authorization": "Bearer " + KEY})
                r = conn.getresponse()
                body = r.read().decode()
                self.assertEqual(r.status, 200, path)
            conn.request("GET", "/ui/", headers={})
            r = conn.getresponse()
            r.read()
            self.assertEqual(r.status, 401)
            conn.close()
        script = (self.app.cfg.module_dir / "ui" / "app.js").read_text(encoding="utf-8")
        for banned in ("window.open", "alert(", "prompt(", "http://", "https://"):
            self.assertNotIn(banned, script.replace("http://www.w3.org/2000/svg", ""))
        self.assertIn("ml-", body + script)

    def test_empty_overview(self):
        self.assertTrue(self.c.get("api/overview")["empty"])
        self.assertEqual(self.c.get("api/transactions")["total"], 0)
        self.assertTrue(self.c.get("api/forecast")["empty"])


class Routes(AppCase):
    def setUp(self):
        super().setUp()
        r = self.c.post("api/import", body=fixture("de_sparkasse.csv").read_bytes(), name="de_sparkasse.csv")
        self.assertEqual(r["added"], 11)

    def test_import_route(self):
        again = self.c.post("api/import", body=fixture("de_sparkasse.csv").read_bytes(), name="de_sparkasse.csv")
        self.assertEqual((again["added"], again["skipped"], again["remembered"]), (0, 11, True))
        with self.assertRaises(AssertionError):
            self.c.post("api/import", body=b"", name="x.csv")
        with self.assertRaises(AssertionError):
            self.c.post("api/import", body=b"%PDF-1.4", name="x.pdf")
        path = self.c.post("api/import-path", {"path": str(fixture("camt053.xml"))})
        self.assertEqual(path[0]["added"], 3)

    def test_overview(self):
        o = self.c.get("api/overview", month="2026-11")
        self.assertEqual((o["income"], o["currency"], o["period"]["label"]), (285000, "EUR", "2026-11"))
        self.assertEqual([t["label"] for t in o["trend"]], ["2026-10", "2026-11"])
        self.assertEqual(o["months"], ["2026-11", "2026-10"])
        self.assertIn("shopping", [c["category"] for c in o["categories"]])

    def test_transactions_and_inline_category(self):
        got = self.c.get("api/transactions", q="Stadtwerke")
        self.assertEqual(got["total"], 2)
        first = got["rows"][0]
        one = self.c.post(f"api/transactions/{first['id']}/category", {"category": "housing", "all": False})
        self.assertEqual(one["changed"], 1)
        both = self.c.post(f"api/transactions/{first['id']}/category", {"category": "energy", "all": True})
        self.assertEqual((both["changed"], both["rule"]), (2, "stadtwerke munchen"))
        cats = [c["id"] for c in self.c.get("api/categories")]
        self.assertIn("energy", cats)
        self.assertIn("groceries", cats)
        with self.assertRaises(AssertionError):
            self.c.post("api/transactions/999999/category", {"category": "x1"})

    def test_budgets_subscriptions_forecast_insights_status_export(self):
        self.c.post("api/budgets", {"category": "shopping", "amount": 500, "month": ""})
        b = self.c.get("api/budgets", month="2026-11")
        self.assertEqual(b["rows"][0]["status"], "over")
        self.assertTrue(any(u["category"] == "utilities" for u in b["unbudgeted"]))
        with self.assertRaises(AssertionError):
            self.c.post("api/budgets", {"category": "shopping", "amount": "lots"})
        self.assertIsInstance(self.c.get("api/subscriptions")["items"], list)
        f = self.c.get("api/forecast", days="30")
        self.assertEqual(len(f["series"]) >= 30, True)
        self.assertIn("fees", self.c.get("api/insights", month="2026-11"))
        self.assertEqual(self.c.get("api/status")["count"], 11)
        saved = self.c.post("api/export", {"month": "2026-11"})
        self.assertTrue(saved["html"].endswith("money-lens-2026-11-report.html"))


if __name__ == "__main__":
    unittest.main()
