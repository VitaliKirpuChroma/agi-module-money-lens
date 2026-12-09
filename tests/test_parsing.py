"""Amounts, dates, descriptions and periods: the notations banks use."""

import datetime as dt
import unittest

from app.amounts import detect_decimal, money, parse_amount
from app.dates import add_months, detect_order, parse_date, split_date
from app.normalize import merchant, normalise
from app.periods import month_of, previous, resolve
from kit import ToolError

D = dt.date


class Amounts(unittest.TestCase):
    def test_notations(self):
        cases = {"1,234.56": 123456, "1.234,56": 123456, "-12,50": -1250, "(12.00)": -1200, "12.00-": -1200,
                 "1'234.50": 123450, "€ 9,99": 999, "£1,938.00": 193800, "12,00 DR": -1200, "45.10 CR": 4510,
                 "−15.00": -1500, "+3.5": 350, "2 950,00": 295000, "1.234.567,89": 123456789}
        for text, cents in cases.items():
            self.assertEqual(parse_amount(text), cents, text)

    def test_not_amounts(self):
        for text in ("", "abc", "2026-11-03", "12/03/2026", "1.2.3,4.5"):
            self.assertIsNone(parse_amount(text), text)

    def test_column_decimal_mark(self):
        self.assertEqual(detect_decimal(["1.234", "12,50", "3,00"]), ",")
        self.assertEqual(detect_decimal(["1,234", "12.50", "3.00"]), ".")
        self.assertEqual(detect_decimal(["1.234"], hint=","), ",")
        self.assertEqual(parse_amount("1.234", ","), 123400)

    def test_numbers_and_money(self):
        self.assertEqual(parse_amount(-31.17), -3117)
        self.assertEqual(money(-123456, "EUR"), "-1,234.56 EUR")
        self.assertEqual(money(500, "", True), "+5.00")


class Dates(unittest.TestCase):
    def test_forms(self):
        self.assertEqual(parse_date("2026-11-03"), D(2026, 11, 3))
        self.assertEqual(parse_date("20261103120000[-5:EST]"), D(2026, 11, 3))
        self.assertEqual(parse_date("03 Nov 2026"), D(2026, 11, 3))
        self.assertEqual(parse_date("Nov 3, 2026"), D(2026, 11, 3))
        self.assertEqual(parse_date("3. März 2026"), D(2026, 3, 3))
        self.assertEqual(parse_date("31/10'26"), D(2026, 10, 31))
        self.assertEqual(parse_date("1/ 5'26", "MDY"), D(2026, 1, 5))
        self.assertEqual(parse_date("Mon, 02 Nov 2026"), D(2026, 11, 2))
        self.assertIsNone(parse_date("31.02.2026"))
        self.assertIsNone(split_date("hello"))

    def test_order_from_all_rows(self):
        self.assertEqual(detect_order(["01/02/2026", "03/04/2026", "13/04/2026"]), "DMY")
        self.assertEqual(detect_order(["01/02/2026", "03/04/2026", "04/13/2026"]), "MDY")
        self.assertEqual(detect_order(["05.01.26", "10.01.26", "02.02.26"], hint="MDY"), "DMY")
        self.assertEqual(detect_order(["01/02/2026", "02/02/2026"], hint="MDY"), "MDY")

    def test_add_months_clamps(self):
        self.assertEqual(add_months(D(2026, 1, 31), 1), D(2026, 2, 28))
        self.assertEqual(add_months(D(2026, 2, 28), 1, 31), D(2026, 3, 31))
        self.assertEqual(add_months(D(2026, 12, 15), -12), D(2025, 12, 15))


class Descriptions(unittest.TestCase):
    def test_noise_is_stripped(self):
        self.assertEqual(normalise("NETFLIX.COM 866-579-7172 CA"), "netflix com ca")
        self.assertEqual(normalise("Kartenzahlung XXXX1234 Café Müller 12.03."), "kartenzahlung cafe muller")
        self.assertEqual(merchant("PAYPAL *SPOTIFY P1A2B3"), "spotify")
        self.assertEqual(merchant("NETFLIX.COM 866-579-7172 CA"), "netflix")
        self.assertEqual(merchant("SEPA-Lastschrift REWE Markt GmbH Berlin"), "rewe markt")
        self.assertEqual(merchant("Apple Pay Starbucks 1234"), "starbucks")
        self.assertEqual(merchant("1234 5678"), "unknown")


class Periods(unittest.TestCase):
    def test_resolve(self):
        today, latest = D(2026, 12, 10), D(2026, 11, 25)
        self.assertEqual(resolve("latest", today, latest).label, "2026-11")
        self.assertEqual(resolve("this_month", today, latest).start, D(2026, 12, 1))
        self.assertEqual(resolve("last_month", today, latest).label, "2026-11")
        p = resolve("2026-01-05..2026-01-10", today, latest)
        self.assertEqual((p.start, p.end, p.days), (D(2026, 1, 5), D(2026, 1, 11), 6))
        self.assertEqual(resolve("2025", today, latest).days, 365)
        self.assertEqual(resolve("last_30_days", today, latest).last, latest)
        with self.assertRaises(ToolError):
            resolve("next tuesday", today, latest)

    def test_payday_months(self):
        p = month_of(D(2026, 11, 26), 25)
        self.assertEqual((p.label, p.start, p.last), ("2026-11", D(2026, 11, 25), D(2026, 12, 24)))
        self.assertEqual(month_of(D(2026, 11, 10), 25).label, "2026-10")
        self.assertEqual(previous(p, 25).start, D(2026, 10, 25))


if __name__ == "__main__":
    unittest.main()
