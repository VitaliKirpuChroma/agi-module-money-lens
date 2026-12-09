"""Every importer on a fixture: CSV (US, German cp1252 with comma decimals, UK debit/credit, headerless), TSV with an Af/Bij column, XLSX, OFX SGML and XML, QIF and CAMT.053."""

import datetime as dt
import unittest

from app.importers import read_statement
from app.importers.decode import decode
from kit import ToolError

from tests.helpers import fixture

D = dt.date


def read(name, memory=None):
    path = fixture(name)
    return read_statement(path.name, path.read_bytes(), memory)


class Memory:
    def __init__(self):
        self.saved = {}

    def layout(self, signature):
        return self.saved.get(signature)

    def remember_layout(self, signature, fmt, layout):
        self.saved[signature] = layout


class Csv(unittest.TestCase):
    def test_us_mdy_signed_amount_and_balance(self):
        s = read("us_checking.csv")
        self.assertEqual(len(s.rows), 21)
        self.assertEqual(s.layout["date_order"], "MDY")
        self.assertEqual(s.layout["decimal"], ".")
        self.assertEqual((s.rows[0].day, s.rows[0].cents), (D(2026, 9, 1), 320000))
        self.assertEqual(s.balances[0][1:3], (D(2026, 11, 25), 561819))

    def test_german_cp1252_comma_decimal_preamble(self):
        s = read("de_sparkasse.csv")
        self.assertEqual(s.layout["encoding"], "cp1252")
        self.assertEqual(s.layout["delimiter"], ";")
        self.assertEqual(s.layout["decimal"], ",")
        self.assertEqual(s.layout["date_order"], "DMY")
        self.assertEqual(s.layout["header_row"], 3)
        self.assertEqual(len(s.rows), 11)
        self.assertEqual(s.account, "DE89370400440532013000")
        self.assertEqual(s.currency, "EUR")
        big = next(r for r in s.rows if "MediaMarkt" in r.description)
        self.assertEqual((big.day, big.cents), (D(2026, 11, 14), -123456))
        self.assertTrue(any("Stadtwerke München" in r.description for r in s.rows))
        self.assertTrue(s.rows[0].description.startswith("Muster GmbH - Gehalt Oktober"))

    def test_debit_credit_columns(self):
        s = read("uk_debit_credit.csv")
        self.assertIn("debit", s.layout["columns"])
        self.assertEqual([r.cents for r in s.rows[:3]], [-6200, -4567, 240000])
        self.assertEqual(s.rows[0].day, D(2026, 11, 3))
        self.assertEqual(s.balances[0][2], 397973)

    def test_headerless_by_content(self):
        s = read("headerless.csv")
        self.assertEqual(s.layout["header_row"], -1)
        self.assertEqual([r.cents for r in s.rows], [-2345, -999, 250000, -6120])
        self.assertEqual(s.rows[1].description, "Spotify AB")
        self.assertEqual(s.balances[0][2], 362881)

    def test_tsv_with_af_bij_indicator(self):
        s = read("nl_ing.tsv")
        self.assertEqual(s.format, "tsv")
        self.assertEqual([r.cents for r in s.rows], [-2345, 275000, -1230, -5400])
        self.assertEqual(s.account, "NL20INGB0001234567")
        self.assertEqual(s.rows[0].day, D(2026, 11, 3))

    def test_layout_is_remembered_and_reused(self):
        memory = Memory()
        first = read("de_sparkasse.csv", memory)
        self.assertFalse(first.remembered)
        self.assertIn(first.signature, memory.saved)
        again = read("de_sparkasse.csv", memory)
        self.assertTrue(again.remembered)
        self.assertEqual(len(again.rows), 11)

    def test_bad_files(self):
        with self.assertRaises(ToolError):
            read_statement("x.csv", b"just,some\nwords,here\n")
        with self.assertRaises(ToolError):
            read_statement("x.pdf", b"%PDF-1.7 ...")
        with self.assertRaises(ToolError):
            read_statement("x.csv", b"")

    def test_decoding(self):
        self.assertEqual(decode("Ä".encode("utf-8"))[1], "utf-8")
        self.assertEqual(decode(b"\xef\xbb\xbfA")[1], "utf-8-sig")
        self.assertEqual(decode("Müller €".encode("cp1252")), ("Müller €", "cp1252"))
        self.assertEqual(decode(b"\x81\xc4")[1], "latin-1")


class Others(unittest.TestCase):
    def test_xlsx_dates_shared_and_inline_strings(self):
        s = read("statement.xlsx")
        self.assertEqual(s.format, "xlsx")
        self.assertEqual([r.day for r in s.rows], [D(2026, 11, 3), D(2026, 11, 6), D(2026, 11, 28), D(2026, 11, 29)])
        self.assertEqual([r.cents for r in s.rows], [-3117, -1099, 295050, -4990])
        self.assertEqual(s.rows[0].description, "Lidl Dienstleistung - Einkauf")
        self.assertEqual(s.rows[3].description, "Deutsche Bahn")
        self.assertEqual(s.currency, "EUR")

    def test_ofx_sgml(self):
        s = read("bank_sgml.ofx")
        self.assertEqual((s.account, s.currency), ("987654321", "USD"))
        self.assertEqual([r.cents for r in s.rows], [-4217, 185000, -999])
        self.assertEqual(s.rows[0].fitid, "2026110301")
        self.assertEqual(s.rows[2].description, "HULU 877-8244858 CA - HULU & LIVE")
        self.assertEqual(s.balances, [("987654321", D(2026, 11, 30), 215033, "USD")])

    def test_ofx_xml_credit_card(self):
        s = read("card_xml.qfx")
        self.assertEqual(s.account, "4111XXXXXXXX1111")
        self.assertEqual([r.cents for r in s.rows], [-8990, -1499, 10489])
        self.assertEqual(s.rows[1].day, D(2026, 11, 9))

    def test_qif(self):
        s = read("card.qif")
        self.assertEqual(s.account, "Visa Card")
        self.assertEqual(s.layout["date_order"], "DMY")
        self.assertEqual([(r.day, r.cents) for r in s.rows], [(D(2026, 10, 31), -2550), (D(2026, 11, 3), -112000), (D(2026, 11, 15), 20000)])
        self.assertEqual([r.hint for r in s.rows], ["entertainment", "household", "transfers"])

    def test_camt053(self):
        s = read("camt053.xml")
        self.assertEqual(s.account, "DE02120300000000202051")
        self.assertEqual([r.cents for r in s.rows], [250000, -78000, -1329])
        self.assertEqual(s.rows[1].description, "Wohnbau Nord eG - Miete November Whg 12")
        self.assertTrue(s.rows[2].description.startswith("Netflix International"))
        self.assertEqual(s.rows[2].day, D(2026, 11, 18))
        self.assertEqual(s.balances[0][1:3], (D(2026, 11, 30), 270671))
        self.assertIn("1 pending entries were left out (only booked ones count)", s.notes)

    def test_xml_entities_are_refused(self):
        bomb = b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa">]><Document><BkToCstmrStmt/></Document>'
        with self.assertRaises(ToolError):
            read_statement("x.xml", bomb)


if __name__ == "__main__":
    unittest.main()
