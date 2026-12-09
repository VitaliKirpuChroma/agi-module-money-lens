"""import_statement and get_status: getting bank exports in, and what is there."""

from kit import Result, obj, string
from kit.text import lines, table

from ..amounts import money
from .base import LensTool


class ImportStatement(LensTool):
    name = "import_statement"
    title = "Import a bank statement"
    description = ("Import a bank or card export (CSV/TSV, XLSX, OFX/QFX, QIF or CAMT.053) from a file or a folder of them. "
                   "Detects the layout, number and date style, categorises every row and skips rows already imported. "
                   "Gives back rows added and skipped, the detected layout and the categories found.")
    input_schema = obj({
        "path": string("Full path of the export file, or of a folder holding several (relative paths are looked up in "
                       "the import folder setting, default Downloads)."),
        "account": string("Name to file these transactions under, like 'Joint account'. Default: the account named "
                          "in the file, else 'main'.", default=""),
    }, required=["path"])
    idempotent = True

    def run(self, args, ctx):
        reports = self.lens.import_path(args["path"], args.get("account", ""))
        parts = []
        for r in reports:
            if "error" in r:
                parts.append(f"{r['name']}: not imported. {r['error']}")
                continue
            head = (f"{r['name']}: {r['added']} new transactions, {r['skipped']} already known "
                    f"({r['first']} to {r['last']}), account {r['account']}.")
            layout = f"Layout: {r['layout']} ({'known layout reused' if r['remembered'] else 'detected and remembered'})."
            cats = ", ".join(f"{k} {v}" for k, v in list(r["categories"].items())[:10])
            extra = [f"{r['unreadable']} lines without a date or amount were skipped." if r["unreadable"] else ""]
            extra += [n + "." for n in r["notes"]]
            parts.append(lines(head, layout, f"Categories: {cats}." if cats else "", *extra))
        added = sum(r.get("added", 0) for r in reports)
        other = sum(r.get("uncategorised", 0) for r in reports)
        nxt = "Next: get_summary for the month, find_insights, or list_subscriptions."
        if other:
            nxt = (f"{other} new rows are 'Other': see them with search_transactions category=other, then "
                   f"categorize_transactions with match=<merchant> to teach a rule. " + nxt)
        return Result(lines(*parts, nxt), data={"imports": reports, "added": added})


class GetStatus(LensTool):
    name = "get_status"
    title = "Money Lens status"
    description = ("Show what Money Lens holds: transaction count and date range per account, last known balances, "
                   "recent imports, learned rules, budgets and settings. Use it first to see whether anything was imported.")
    input_schema = obj({})
    read_only = True

    def run(self, args, ctx):
        s = self.lens.status()
        if not s["count"]:
            return Result(lines("Money Lens has no transactions yet.",
                                f"Import folder: {s['import_folder']}. Home currency {s['home_currency']}, "
                                f"months start on day {s['month_start_day']}.",
                                "Next: call import_statement with the path of a bank export."), data=s)
        accounts = table(s["accounts"], [("account", "account"), ("n", "rows"), ("first", "from"), ("last", "to"),
                                         ("currency", "currency")])
        balances = "; ".join(f"{b['account']} {money(b['cents'], b['currency'])} on {b['day'].isoformat()}"
                             for b in s["balances"]) or "none in the files"
        recent = "; ".join(f"{i['name']} (+{i['added']}, {i['skipped']} known)" for i in s["recent"][:3])
        return Result(lines(
            f"{s['count']} transactions from {s['first']} to {s['last']} in {len(s['accounts'])} account(s).",
            accounts,
            f"Balances: {balances}.",
            f"Imports: {s['imports']} (latest: {recent}). Layouts remembered: {s['layouts']}. "
            f"Learned rules: {s['rules']}. Budgets: {s['budgets']}. Uncategorised: {s['uncategorised']}.",
            f"Settings: home currency {s['home_currency']}, months start on day {s['month_start_day']}, "
            f"import folder {s['import_folder']}, reports go to {s['export_folder']}.",
        ), data={k: v for k, v in s.items() if k != "balances"})
