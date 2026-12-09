"""set_budget and get_budgets: monthly limits per category and how each is going."""

from kit import Result, number, obj, string
from kit.text import lines, table

from ..amounts import money
from .base import LensTool


class SetBudget(LensTool):
    name = "set_budget"
    title = "Set a monthly budget"
    description = ("Set a monthly budget for a spending category, for every month or one month (YYYY-MM); amount 0 "
                   "removes it. Money Lens sends budget_exceeded when an import takes a category over. Gives back "
                   "the budget and this month's spending so far.")
    input_schema = obj({
        "category": string("The spending category, like groceries or eating_out."),
        "amount": number("The monthly limit in your home currency, like 400. 0 removes the budget.", minimum=0),
        "month": string("Only for this month, like 2026-12. Leave out for every month.", default=""),
    }, required=["category", "amount"])
    idempotent = True

    def run(self, args, ctx):
        b = self.lens.set_budget(args["category"], args["amount"], args.get("month", ""))
        when = "every month" if b["month"] == "*" else b["month"]
        if not b["cents"]:
            return Result(f"Removed the {b['label']} budget for {when}.", data=b)
        state = self.lens.budgets(b["month"] if b["month"] != "*" else "")
        row = next((r for r in state["rows"] if r["category"] == b["category"]), None)
        now = (f" In {state['period'].label}: spent {money(row['spent'], state['currency'])} "
               f"({row['used_pct']}%), {row['status']}.") if row else ""
        return Result(f"Budget for {b['label']}: {money(b['cents'], self.lens.home)} {when}.{now}", data=b)


class GetBudgets(LensTool):
    name = "get_budgets"
    title = "Budget progress"
    description = ("Show budget progress for a month: per category the budget, spent, left, percent used, the "
                   "projected month-end at the current pace and a status (on track, close, over pace, over).")
    input_schema = obj({"month": string("The month, like 2026-11. Default: the month of your newest transaction.",
                                        default="")})
    read_only = True

    def run(self, args, ctx):
        b = self.lens.budgets(args.get("month", ""))
        cur = b["currency"]
        p = b["period"]
        if not b["rows"]:
            return Result(lines(f"No budgets for {p.label}.",
                                "Set one with set_budget, like category=groceries amount=400."), data={"rows": []})
        rows = [{**r, "budget_t": money(r["budget"]), "spent_t": money(r["spent"]), "left_t": money(r["left"], "", True),
                 "pct": f"{r['used_pct']}%", "proj": money(r["projected"])} for r in b["rows"]]
        total_b = sum(r["budget"] for r in b["rows"])
        total_s = sum(r["spent"] for r in b["rows"])
        loose = sorted(b["unbudgeted"], key=lambda x: -x[1])[:5]
        return Result(lines(
            f"Budgets {p.describe()}, {cur}: {money(total_s)} spent of {money(total_b)}.",
            table(rows, [("label", "category"), ("budget_t", "budget"), ("spent_t", "spent"), ("left_t", "left"),
                         ("pct", "used"), ("proj", "pace to"), ("status", "status")]),
            ("Spending without a budget: " + ", ".join(f"{self.lens.label(c)} {money(v)}" for c, v in loose) + ".") if loose else "",
        ), data={"period": p.label, "rows": b["rows"]})
