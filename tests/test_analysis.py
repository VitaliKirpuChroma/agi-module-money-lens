"""Recurring detection, the forecast, budgets with their events, summaries and insights."""

import datetime as dt
import unittest

from app import analysis
from app.forecast import forecast
from app.periods import month, previous
from app.recurring import detect

from tests.helpers import TODAY, AppCase, monthly, txn

D = dt.date
EXCLUDED = ("income", "transfers", "savings")


class RecurringDetection(unittest.TestCase):
    def history(self):
        rows = []
        rows += monthly(D(2026, 1, 14), 11, [-1549] * 9 + [-1799] * 2, "NETFLIX.COM 866-579-7172", "subscriptions", 1)
        rows += monthly(D(2026, 1, 1), 12, 320000, "ACME PAYROLL", "income", 100)
        rows += monthly(D(2026, 1, 3), 12, [-8000, -9100, -7600, -8800, -9500, -7000, -6900, -7300, -8100, -9900, -10400, -9800],
                        "STADTWERKE STROM", "utilities", 200)
        rows += [txn(300, D(2025, 3, 2), -9900, "AMAZON PRIME ANNUAL", "subscriptions"),
                 txn(301, D(2026, 3, 1), -9900, "AMAZON PRIME ANNUAL", "subscriptions")]
        rows += [txn(400 + k, D(2026, 9, 7) + dt.timedelta(days=7 * k), -1200, "YOGA CLASS", "health") for k in range(12)]
        rows += [txn(500 + k, D(2026, 1, 1) + dt.timedelta(days=d), -2000 - 300 * k, "REWE MARKT", "groceries")
                 for k, d in enumerate([2, 5, 9, 20, 22, 40, 41, 70, 99, 101, 150, 200])]
        rows += monthly(D(2025, 1, 20), 8, -999, "OLD GYM", "subscriptions", 600)
        rows += monthly(D(2025, 12, 5), 12, -499, "ICLOUD STORAGE", "subscriptions", 700)
        return rows

    def test_finds_cadences_amounts_and_rises(self):
        found = {r.merchant: r for r in detect(self.history(), TODAY)}
        netflix = found["netflix"]
        self.assertEqual((netflix.cadence, netflix.kind, netflix.cents, netflix.active), ("monthly", "subscription", -1799, True))
        self.assertEqual(netflix.changes, [(D(2026, 10, 14), 1549, 1799)])
        self.assertEqual(netflix.next_due, D(2026, 12, 14))
        self.assertEqual(netflix.yearly, 1799 * 12)
        self.assertEqual(found["acme payroll"].kind, "income")
        power = found["stadtwerke strom"]
        self.assertFalse(power.fixed)
        self.assertEqual((power.kind, power.changes), ("bill", []))
        self.assertEqual((found["amazon prime"].cadence, found["amazon prime"].next_due), ("yearly", D(2027, 3, 1)))
        self.assertEqual(found["yoga class"].cadence, "weekly")
        self.assertNotIn("rewe markt", found)
        self.assertFalse(found["old gym"].active)
        self.assertTrue(found["icloud storage"].forgotten)
        self.assertFalse(netflix.forgotten)

    def test_two_plans_from_one_merchant(self):
        rows = monthly(D(2026, 5, 2), 6, -99, "APPLE.COM/BILL", "subscriptions", 1)
        rows += monthly(D(2026, 5, 9), 6, -999, "APPLE.COM/BILL", "subscriptions", 50)
        found = [r for r in detect(rows, TODAY) if r.merchant == "apple bill"]
        self.assertEqual(sorted(r.cents for r in found), [-999, -99])

    def test_one_extra_charge_does_not_hide_it(self):
        rows = monthly(D(2026, 9, 14), 3, -1799, "NETFLIX.COM", "subscriptions", 1)
        rows.append(txn(99, D(2026, 11, 21), -1799, "NETFLIX.COM", "subscriptions"))
        found = detect(rows, TODAY)
        self.assertEqual([(r.merchant, r.cadence, r.count) for r in found], [("netflix", "monthly", 3)])

    def test_due_dates(self):
        r = next(x for x in detect(monthly(D(2026, 8, 31), 4, -500, "GYM CLUB", "health"), TODAY))
        self.assertEqual(r.due_dates(D(2026, 12, 11), D(2027, 3, 1)), [D(2026, 12, 31), D(2027, 1, 31), D(2027, 2, 28)])


class Forecast(unittest.TestCase):
    def test_projection_and_assumptions(self):
        rows = monthly(D(2026, 7, 1), 5, 300000, "ACME PAYROLL", "income", 1)
        rows += monthly(D(2026, 7, 3), 5, -100000, "RENT OAK", "rent", 20)
        rows += [txn(100 + k, D(2026, 9, 1) + dt.timedelta(days=k), -1000, f"SHOP {chr(65 + k % 26)}{chr(65 + k // 26)}", "shopping")
                 for k in range(91)]
        rec = detect(rows, TODAY)
        f = forecast(rows, rec, today=TODAY, days=30, currency="EUR", start_balance=500000, origin=TODAY,
                     balance_note="given", excluded=("transfers",))
        self.assertEqual(f["daily_spending"], 1000)
        self.assertEqual([e["date"] for e in f["events"]], ["2027-01-01", "2027-01-03"])
        self.assertEqual(f["end_balance"], 500000 + 300000 - 100000 - 30 * 1000)
        self.assertEqual(f["lowest"]["date"], "2026-12-31")
        self.assertTrue(any("a day" in a for a in f["assumptions"]))

    def test_estimates_from_an_old_balance(self):
        rows = monthly(D(2026, 7, 1), 5, 300000, "ACME PAYROLL", "income", 1)
        f = forecast(rows, detect(rows, TODAY), today=TODAY, days=10, currency="EUR", start_balance=0,
                     origin=D(2026, 11, 30), balance_note="old", excluded=("transfers",))
        self.assertEqual(f["today_balance"], 300000)
        self.assertEqual(f["events"], [])
        self.assertTrue(any("estimate" in a for a in f["assumptions"]))


class Summaries(unittest.TestCase):
    def test_summary_and_insights(self):
        nov, octo = month(2026, 11), month(2026, 10)
        rows = [txn(1, D(2026, 10, 1), 300000, "SALARY", "income"), txn(2, D(2026, 10, 5), -20000, "REWE", "groceries"),
                txn(3, D(2026, 11, 1), 300000, "SALARY", "income"), txn(4, D(2026, 11, 5), -30000, "REWE", "groceries"),
                txn(5, D(2026, 11, 6), -50000, "TO SAVINGS", "savings"), txn(6, D(2026, 11, 7), 1000, "REWE REFUND", "groceries"),
                txn(7, D(2026, 11, 8), -495, "KONTOFUEHRUNG", "fees"), txn(8, D(2026, 11, 9), -1000, "USD THING", "shopping", currency="USD"),
                txn(9, D(2026, 11, 12), -4500, "ZALANDO", "shopping"), txn(10, D(2026, 11, 13), -4500, "ZALANDO", "shopping")]
        rows += [txn(20 + k, D(2026, 6, 1) + dt.timedelta(days=9 * k), -(2500 + 100 * (k % 3)), "ARAL", "transport") for k in range(10)]
        rows.append(txn(40, D(2026, 11, 20), -25000, "ARAL BIG", "transport"))
        s = analysis.summary(rows, nov, octo, "EUR", EXCLUDED, str)
        self.assertEqual((s["income"], s["spending"]), (300000, 29000 + 495 + 9000 + 25000))
        groceries = next(r for r in s["categories"] if r["category"] == "groceries")
        self.assertEqual((groceries["spent"], groceries["previous"], groceries["change_pct"]), (29000, 20000, 45))
        self.assertEqual(s["other_currencies"], {"USD": -1000})
        i = analysis.insights(rows, nov, octo, "EUR", EXCLUDED, str, [])
        self.assertEqual(i["fees"]["total"], 495)
        self.assertEqual(i["duplicates"][0]["ids"], [9, 10])
        self.assertEqual(i["unusual"][0]["id"], 40)
        self.assertEqual(previous(nov).label, "2026-10")


class BudgetsAndEvents(AppCase):
    def test_budget_progress_and_exceeded_event(self):
        self.lens.set_budget("groceries", 50)
        self.lens.set_budget("rent", 2000, "2026-11")
        self.load("de_sparkasse.csv")
        rows = {r["category"]: r for r in self.lens.budgets("2026-11")["rows"]}
        self.assertEqual(rows["groceries"]["status"], "on track")
        self.assertEqual(rows["rent"]["spent"], 95000)
        text = "Datum;Text;Betrag\n20.11.2026;EDEKA Center;-80,00\n"
        r = self.lens.import_bytes("more.csv", text.encode())
        self.assertIn("budget_exceeded", r["events"])
        over = [e for e in self.agi.events if e["type"] == "budget_exceeded"]
        self.assertEqual([(e["key"], "2026-11" in e["text"]) for e in over], [("groceries", False), ("groceries", True)])
        self.lens.import_bytes("more2.csv", "Datum;Text;Betrag\n21.11.2026;EDEKA Center;-5,00\n".encode())
        self.assertEqual(len([e for e in self.agi.events if e["type"] == "budget_exceeded"]), 2)
        self.lens.set_budget("groceries", 0)
        self.assertNotIn("groceries", {r["category"] for r in self.lens.budgets("2026-11")["rows"]})

    def test_subscription_and_price_events(self):
        self.load("us_checking.csv")
        types = self.agi.types()
        self.assertEqual(types[0], "import_done")
        self.assertEqual(types.count("new_subscription"), 2)
        rise = next(e for e in self.agi.events if e["type"] == "price_increase")
        self.assertIn("15.49", rise["text"])
        self.assertEqual(rise["name"], "Netflix")
        self.load("us_checking.csv")
        self.assertEqual(self.agi.types()[-1], "import_done")
        self.assertEqual(self.agi.types().count("price_increase"), 1)


if __name__ == "__main__":
    unittest.main()
