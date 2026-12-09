"""Importing into the ledger: dedupe of re-exports and overlaps, categorisation from the merchant table, and rules learned from corrections."""

import unittest

from app.categories import Categorizer

from tests.helpers import AppCase, fixture


class Dedupe(AppCase):
    def test_same_file_twice_adds_nothing(self):
        first = self.load("us_checking.csv")
        again = self.load("us_checking.csv")
        self.assertEqual((first["added"], first["skipped"]), (21, 0))
        self.assertEqual((again["added"], again["skipped"]), (0, 21))
        self.assertEqual(self.lens.ledger.stats()["count"], 21)

    def test_overlapping_export_adds_only_new_rows(self):
        lines = fixture("us_checking.csv").read_text().splitlines()
        head, rows = lines[0], lines[1:]
        older = "\n".join([head] + rows[:14])
        newer = "\n".join([head] + rows[10:])
        self.assertIn("10/14/2026,NETFLIX.COM 866-579-7172 CA", newer)
        newer = newer.replace("10/14/2026,NETFLIX.COM 866-579-7172 CA", "10/14/2026,NETFLIX.COM  866-111-2222  CA")
        self.assertEqual(self.lens.import_bytes("older.csv", older.encode())["added"], 14)
        r = self.lens.import_bytes("newer.csv", newer.encode())
        self.assertEqual((r["added"], r["skipped"]), (7, 4))
        self.assertEqual(self.lens.ledger.stats()["count"], 21)

    def test_identical_rows_in_one_file_are_kept(self):
        text = "Date,Description,Amount\n2026-11-03,COFFEE SHOP,-3.00\n2026-11-03,COFFEE SHOP,-3.00\n"
        self.assertEqual(self.lens.import_bytes("a.csv", text.encode())["added"], 2)
        bigger = text + "2026-11-03,COFFEE SHOP,-3.00\n"
        r = self.lens.import_bytes("b.csv", bigger.encode())
        self.assertEqual((r["added"], r["skipped"]), (1, 2))

    def test_accounts_are_kept_apart(self):
        self.load("headerless.csv", account="A")
        r = self.load("headerless.csv", account="B")
        self.assertEqual(r["added"], 4)

    def test_ofx_fitid_skips_even_when_text_changes(self):
        self.load("bank_sgml.ofx")
        data = fixture("bank_sgml.ofx").read_bytes().replace(b"SAFEWAY #1234", b"SAFEWAY STORE 1234")
        self.assertEqual(self.lens.import_bytes("again.ofx", data)["added"], 0)


class Categories(AppCase):
    def test_table_covers_international_merchants(self):
        c = Categorizer()
        cases = {"REWE Markt GmbH": "groceries", "TESCO STORES 3021": "groceries", "Carrefour Market Lyon": "groceries",
                 "NETFLIX.COM": "subscriptions", "AMAZON PRIME*2K4": "subscriptions", "AMZN Mktp DE*2K4L9": "shopping",
                 "DB Vertrieb GmbH": "transport", "Uber *Trip": "transport", "Zahlung über PayPal": "shopping",
                 "Café Müller": "eating_out", "Lieferando.de": "eating_out", "Stadtwerke München Strom": "utilities",
                 "Miete Dezember Hausverwaltung": "rent", "Kontoführungsentgelt": "fees", "Geldautomat Sparkasse": "cash",
                 "Gehalt November": "income", "Allianz Versicherung": "insurance", "Trade Republic Sparplan": "savings",
                 "Ueberweisung an J. Smith": "transfers", "Apotheke am Markt": "health", "Fressnapf": "pets",
                 "Finanzamt Berlin": "taxes", "Mercadona Valencia": "groceries", "Albert Heijn 1403": "groceries"}
        for text, want in cases.items():
            self.assertEqual(c.categorize(text, -100)[0], want, text)
        self.assertEqual(c.categorize("Some Unknown Shop Ltd", -100), ("shopping", "table"))
        self.assertEqual(c.categorize("Mystery Person", 5000), ("income", "default"))
        self.assertEqual(c.categorize("Mystery Person", -5000), ("other", "default"))
        self.assertGreater(c.keyword_count(), 1000)

    def test_import_categorises_rows(self):
        r = self.load("de_sparkasse.csv")
        cats = {t.description.split(" - ")[0]: t.category for t in self.lens.ledger.txns()}
        self.assertEqual(cats["Muster GmbH"], "income")
        self.assertEqual(cats["Hausverwaltung Schmidt"], "rent")
        self.assertEqual(cats["Café Müller"], "eating_out")
        self.assertEqual(cats["dm-drogerie markt"], "personal_care")
        self.assertEqual(r["uncategorised"], 0)

    def test_learned_rule_applies_now_and_to_future_imports(self):
        self.load("headerless.csv")
        got = self.lens.categorize("Fuel", match="ARAL tankstelle")
        self.assertEqual((got["category"], got["changed"], got["rule"]), ("fuel", 1, "aral tankstelle"))
        text = "2026-12-01,ARAL TANKSTELLE 445,-55.00,100.00\n2026-12-02,REWE,-5.00,95.00\n"
        self.lens.import_bytes("next.csv", text.encode())
        later = {t.description: t.category for t in self.lens.ledger.txns()}
        self.assertEqual(later["ARAL TANKSTELLE 445"], "fuel")
        self.assertEqual(later["REWE"], "groceries")

    def test_manual_change_by_id_does_not_make_a_rule(self):
        self.load("headerless.csv")
        t = self.lens.ledger.txns()[0]
        self.lens.categorize("gifts_charity", ids=[t.id])
        self.assertEqual(self.lens.ledger.by_ids([t.id])[0].source, "manual")
        self.assertEqual(self.lens.ledger.rules(), [])


if __name__ == "__main__":
    unittest.main()
