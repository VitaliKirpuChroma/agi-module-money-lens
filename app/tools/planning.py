"""list_subscriptions, forecast_balance and export_report: what repeats, what is coming, and files to keep."""

from kit import Result, boolean, integer, number, obj, string
from kit.text import lines, table

from ..amounts import money
from ..analysis import NOT_ADVICE
from .base import PERIOD, LensTool

KINDS = {"subscriptions": ("subscription",), "outgoing": ("subscription", "bill", "transfer"),
         "income": ("income",), "all": ("subscription", "bill", "transfer", "income")}


class ListSubscriptions(LensTool):
    name = "list_subscriptions"
    title = "Subscriptions and recurring payments"
    description = ("List recurring payments found in your history (subscriptions, bills, standing transfers, or "
                   "recurring income): how often, the amount, the yearly cost, the next expected date, price rises, "
                   "and old never-changing subscriptions you may have forgotten.")
    input_schema = obj({
        "show": string("subscriptions, outgoing (subscriptions, bills and transfers), income, or all.",
                       enum=list(KINDS), default="outgoing"),
        "include_stopped": boolean("Also list ones that seem to have stopped.", default=False),
    })
    read_only = True

    def run(self, args, ctx):
        self.lens.require_data()
        found = [r for r in self.lens.recurring() if r.kind in KINDS[args["show"]]
                 and (r.active or args["include_stopped"])]
        if not found:
            return Result("No recurring payments of that kind found yet (it needs about three payments in a row, "
                          "two for yearly ones).", data={"items": []})
        rows = []
        for r in found:
            notes = []
            if r.changes:
                d, a, b = r.changes[-1]
                notes.append(f"{'up' if b > a else 'down'} {money(a)}->{money(b)} {d.isoformat()}")
            if r.forgotten:
                notes.append("old, never changed: still used?")
            if not r.active:
                notes.append("stopped")
            rows.append({"name": r.name, "kind": r.kind, "every": r.cadence, "amount": money(abs(r.cents), r.currency),
                         "year": money(r.yearly), "next": r.next_due.isoformat() if r.active else "-",
                         "notes": "; ".join(notes)})
        out_year = sum(r.yearly for r in found if r.active and r.cents < 0)
        subs_year = sum(r.yearly for r in found if r.active and r.kind == "subscription")
        cur = found[0].currency
        head = f"{sum(1 for r in found if r.active)} active recurring items"
        if out_year:
            head += f", {money(out_year, cur)} a year going out"
        if subs_year:
            head += f" ({money(subs_year, cur)} of it subscriptions)"
        return Result(lines(
            head + ".",
            table(rows, [("name", "name"), ("kind", "kind"), ("every", "every"), ("amount", "amount"),
                         ("year", "a year"), ("next", "next"), ("notes", "notes")]),
            "If one is wrong (a transfer counted as a subscription), refile it with categorize_transactions match=<name>.",
        ), data={"items": [r.as_dict() for r in found]})


class ForecastBalance(LensTool):
    name = "forecast_balance"
    title = "Forecast the balance"
    description = ("Forecast the balance for the next days from the last known balance, recurring payments and "
                   "income on their expected dates, and your average non-recurring daily spending. Gives back the end "
                   "balance, the lowest point, the upcoming items and every assumption made.")
    input_schema = obj({
        "days": integer("How many days ahead.", minimum=7, maximum=365, default=60),
        "account": string("Only this account (see get_status). Default: all accounts together.", default=""),
        "start_balance": number("Today's balance, if you know it better than the last statement."),
    })
    read_only = True

    def run(self, args, ctx):
        f = self.lens.forecast(args["days"], args.get("account", ""), args.get("start_balance"))
        cur = f["currency"]
        start = f["today_balance"]
        upcoming = [{"date": e["date"], "name": e["name"], "amount": money(e["cents"], "", True), "kind": e["kind"]}
                    for e in f["events"][:15]]
        low = f["lowest"]
        return Result(lines(
            f"In {f['days']} days: {money(f['end_balance'], cur)} (from {money(start, cur)} today, "
            f"{money(f['end_balance'] - start, '', True)}). Lowest point {money(low['balance'], cur)} on {low['date']}.",
            f"Recurring in {money(f['recurring_in'])}, recurring out {money(f['recurring_out'])}, other spending "
            f"{money(f['daily_spending'])} a day.",
            table(upcoming, ["date", "name", "amount", "kind"]) if upcoming else "No recurring items fall in this window.",
            (f"And {len(f['events']) - 15} more." if len(f["events"]) > 15 else ""),
            "Assumptions:", *("- " + a for a in f["assumptions"]),
            "A projection from past patterns, not a promise, and not financial advice.",
        ), data={k: v for k, v in f.items() if k != "series"})


class ExportReport(LensTool):
    name = "export_report"
    title = "Export a report"
    description = ("Write the period's transactions as CSV and a monthly report as one HTML file (tiles, category "
                   "bars, changes, recurring payments, what stands out) to your report folder. Gives back the two paths.")
    input_schema = obj({
        "period": PERIOD,
        "folder": string("Write here instead of the report folder setting.", default=""),
    })

    def run(self, args, ctx):
        r = self.lens.export(args.get("period", "latest"), args.get("folder", ""))
        s = r["summary"]
        return Result(lines(
            f"Wrote the {s['period']['label']} report ({r['count']} transactions):",
            f"- {r['html']}", f"- {r['csv']}",
            f"Spending {money(s['spending'], s['currency'])}, income {money(s['income'], s['currency'])}. {NOT_ADVICE}",
        ), data={"html": r["html"], "csv": r["csv"]}, files=[r["html"], r["csv"]])
