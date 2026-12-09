"""get_summary, search_transactions, categorize_transactions and find_insights: looking at the money and filing it."""

from kit import Result, array, boolean, integer, number, obj, string
from kit.text import clip, lines, more, table

from ..amounts import money
from ..analysis import NOT_ADVICE
from .base import PERIOD, LensTool


def _pct(value):
    return f"{value:+d}%" if value is not None else "new"


class GetSummary(LensTool):
    name = "get_summary"
    title = "Income and spending summary"
    description = ("Summarise a period: income, spending and net, and spending by category with the change against "
                   "the period before. Use it for 'how much did I spend in November' or 'where does my money go'.")
    input_schema = obj({"period": PERIOD})
    read_only = True

    def run(self, args, ctx):
        s = self.lens.summary(args.get("period", "latest"))
        cur = s["currency"]
        p, prev = s["period"], s["previous"]
        rate = f" (kept {s['savings_rate']}% of income)" if s["savings_rate"] is not None else ""
        rows = [{"label": r["label"], "spent": money(r["spent"], ""), "share": f"{r['share']}%",
                 "prev": money(r["previous"], ""), "change": f"{money(r['change'], '', True)} ({_pct(r['change_pct'])})"}
                for r in s["categories"]]
        others = ", ".join(money(v, k) for k, v in s["other_currencies"].items())
        return Result(lines(
            f"{p['label']} ({p['start']} to {p['last']}), {cur}: income {money(s['income'])}, spending "
            f"{money(s['spending'])}, net {money(s['net'], '', True)}{rate}; {s['count']} transactions.",
            f"{s['previous_period']['label']}: income {money(prev['income'])}, spending {money(prev['spending'])}, "
            f"net {money(prev['net'], '', True)}.",
            table(rows, [("label", "category"), ("spent", "spent"), ("share", "share"), ("prev", "before"),
                         ("change", "change")]) if rows else "No spending in this period.",
            f"Not counted (other currencies): {others}." if others else "",
            "Transfers between accounts and savings are not spending. Next: find_insights for what stands out.",
        ), data=s)


class SearchTransactions(LensTool):
    name = "search_transactions"
    title = "Search transactions"
    description = ("Find transactions by text, category, amount range, direction and dates, newest first by default. "
                   "Gives back a page of rows with their ids (for categorize_transactions) and the total of all matches.")
    input_schema = obj({
        "text": string("Words to find in the description or merchant, like 'amazon'.", default=""),
        "category": string("Only this category, like groceries, eating_out, other (uncategorised).", default=""),
        "period": string("A period instead of dates: latest, YYYY-MM, YYYY, last_90_days.", default=""),
        "date_from": string("First date, like 2026-01-01.", default=""),
        "date_to": string("Last date, like 2026-03-31.", default=""),
        "min_amount": number("Smallest amount, ignoring sign, like 50.", minimum=0),
        "max_amount": number("Largest amount, ignoring sign.", minimum=0),
        "direction": string("out (money spent), in (money received) or all.", enum=["all", "out", "in"], default="all"),
        "sort": string("Order of the rows.", enum=["newest", "oldest", "largest"], default="newest"),
        "limit": integer("Rows per page.", minimum=1, maximum=200, default=30),
        "offset": integer("Rows to skip, for the next page.", minimum=0, default=0),
    })
    read_only = True

    def run(self, args, ctx):
        self.lens.require_data()
        rows, total, cents = self.lens.search(
            text=args["text"], category=args["category"], period=args["period"], date_from=args["date_from"],
            date_to=args["date_to"], min_amount=args.get("min_amount"), max_amount=args.get("max_amount"),
            direction=args["direction"], sort=args["sort"], limit=args["limit"], offset=args["offset"])
        if not total:
            return "No transactions match. Loosen the filters (category names: see get_summary)."
        shown = [{"id": t.id, "date": t.day.isoformat(), "amount": money(t.cents, t.currency, True),
                  "category": t.category, "description": clip(t.description, 70)} for t in rows]
        return Result(lines(
            f"{total} transactions match, together {money(cents, '', True)}.",
            table(shown, ["id", "date", "amount", "category", "description"]),
            more(len(rows), total, args["offset"], "transactions"),
            "To refile: categorize_transactions with ids, or with match=<merchant> to teach a rule.",
        ), data={"total": total, "sum": cents / 100, "rows": [t.as_dict() for t in rows]})


class CategorizeTransactions(LensTool):
    name = "categorize_transactions"
    title = "Set categories and learn a rule"
    description = ("Set the category of transactions by match (text in the description: every match changes and, by "
                   "default, a rule is remembered for future imports) or by ids. New category names are allowed. "
                   "Gives back how many changed.")
    input_schema = obj({
        "category": string("The category, like groceries, eating_out, subscriptions, transfers, or a new one."),
        "match": string("Text found in the descriptions, like 'netflix' or 'acme gmbh'.", default=""),
        "ids": array("Transaction ids from search_transactions.", {"type": "integer"}, max_items=500),
        "remember": boolean("Remember match as a rule for future imports.", default=True),
    }, required=["category"])
    idempotent = True

    def run(self, args, ctx):
        r = self.lens.categorize(args["category"], args.get("match", ""), args.get("ids") or [], args["remember"])
        return Result(lines(
            f"{r['changed']} transactions are now {r['label']}.",
            f"Rule remembered: descriptions with '{r['rule']}' are {r['label']} from now on." if r["rule"] else "",
            f"'{r['category']}' is a new category." if r["new_category"] else "",
        ), data=r)


class FindInsights(LensTool):
    name = "find_insights"
    title = "Find what stands out"
    description = ("Find what stands out in a period: the biggest changes by category, unusual transactions (by "
                   "z-score against your history), bank fees paid, possible duplicate charges, price rises and "
                   "possibly forgotten subscriptions. Facts, not financial advice.")
    input_schema = obj({"period": PERIOD})
    read_only = True

    def run(self, args, ctx):
        i = self.lens.insights(args.get("period", "latest"))
        s = i["summary"]
        cur = s["currency"]
        out = [f"{s['period']['label']}: spending {money(s['spending'], cur)}, income {money(s['income'], cur)}, "
               f"net {money(s['net'], cur, True)}."]
        if i["changes"]:
            out.append("Biggest changes against " + s["previous_period"]["label"] + ": " + "; ".join(
                f"{c['label']} {money(c['change'], '', True)} ({_pct(c['change_pct'])})" for c in i["changes"]) + ".")
        if i["unusual"]:
            out.append("Unusual transactions:")
            out.append(table([{"id": u["id"], "date": u["date"], "amount": money(-u["amount"]),
                               "typical": money(u["typical"]), "z": u["z"], "description": clip(u["description"], 50)}
                              for u in i["unusual"]], ["id", "date", "amount", "typical", "z", "description"]))
        fees = i["fees"]
        if fees["count"]:
            out.append(f"Bank fees and interest: {money(fees['total'], cur)} in {fees['count']} charges.")
        for d in i["duplicates"]:
            out.append(f"Possible duplicate charge: {clip(d['description'], 50)} {money(-d['amount'], cur)} on "
                       f"{' and '.join(d['dates'])} (ids {d['ids'][0]}, {d['ids'][1]}).")
        for r in i["price_rises"]:
            out.append(f"Price rise: {r['name']} {money(r['from'], cur)} to {money(r['to'], cur)} on {r['date']} "
                       f"(+{money(r['yearly_extra'], cur)} a year).")
        if i["forgotten"]:
            out.append("Old subscriptions that never changed (check you still use them): " +
                       ", ".join(f"{f['name']} {money(round(-f['amount'] * 100), cur)}/{f['cadence']}" for f in i["forgotten"]) + ".")
        if i["uncategorised"]:
            out.append(f"{i['uncategorised']} transactions are uncategorised (search_transactions category=other).")
        if len(out) == 1:
            out.append("Nothing unusual: no big changes, odd amounts, fees or duplicates.")
        out.append(NOT_ADVICE)
        return Result(lines(*out), data=i)
