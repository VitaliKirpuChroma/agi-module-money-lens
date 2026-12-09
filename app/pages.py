"""The page's JSON routes: the dashboard's overview, transactions with
inline category edits, subscriptions, budgets, the forecast, insights,
saving the report, and importing: dropped files' bytes, or a picked path."""

import urllib.parse

from kit import App, HttpError, Request

from .lens import MoneyLens


def _txn(t, lens: MoneyLens) -> dict:
    d = t.as_dict()
    d["label"] = lens.label(t.category)
    return d


def add_routes(app: App, lens: MoneyLens) -> None:
    def overview(req: Request):
        return lens.overview(req.arg("month"), req.int_arg("months", 12, 1, 24))

    def import_path(req: Request):
        body = req.json() or {}
        path = str(body.get("path") or "").strip()
        if not path:
            raise HttpError(400, "choose a file first")
        return lens.import_path(path, str(body.get("account") or ""))

    def export(req: Request):
        body = req.json() or {}
        r = lens.export(str(body.get("month") or ""))
        return {"html": r["html"], "csv": r["csv"], "count": r["count"]}

    def transactions(req: Request):
        if not lens.latest():
            return {"rows": [], "total": 0, "sum": 0}
        rows, total, cents = lens.search(text=req.arg("q"), category=req.arg("category"), period=req.arg("month"),
                                         direction=req.arg("direction") or "all", sort=req.arg("sort") or "newest",
                                         limit=req.int_arg("limit", 100, 1, 500), offset=req.int_arg("offset", 0, 0))
        return {"rows": [_txn(t, lens) for t in rows], "total": total, "sum": cents}

    def set_category(req: Request):
        body = req.json() or {}
        try:
            tx_id = int(req.params["id"])
        except ValueError:
            raise HttpError(400, "the transaction id is a number") from None
        found = lens.ledger.by_ids([tx_id])
        if not found:
            raise HttpError(404, f"no transaction {tx_id}")
        category = str(body.get("category") or "")
        if body.get("all"):
            return lens.categorize(category, match=found[0].merchant, ids=[tx_id], remember=True)
        return lens.categorize(category, ids=[tx_id])

    def categories(req: Request):
        known = dict(lens.cats.labels)
        for c in lens.ledger.categories_in_use():
            known.setdefault(c, lens.label(c))
        return [{"id": k, "label": v} for k, v in sorted(known.items(), key=lambda kv: kv[1])]

    def subscriptions(req: Request):
        items = lens.recurring() if lens.latest() else []
        return {"items": [r.as_dict() for r in items], "currency": lens.home}

    def budgets(req: Request):
        b = lens.budgets(req.arg("month"))
        return {"month": b["period"].label, "rows": b["rows"], "currency": b["currency"],
                "unbudgeted": [{"category": c, "label": lens.label(c), "spent": v} for c, v in b["unbudgeted"]]}

    def save_budget(req: Request):
        body = req.json() or {}
        try:
            amount = float(body.get("amount") or 0)
        except (TypeError, ValueError):
            raise HttpError(400, "amount is a number") from None
        return lens.set_budget(str(body.get("category") or ""), amount, str(body.get("month") or ""))

    def do_import(req: Request):
        name = urllib.parse.unquote(req.arg("name") or "statement.csv")[:200]
        if not req.body:
            raise HttpError(400, "the request has no file in it")
        return lens.import_bytes(name, req.body, req.arg("account"))

    def forecast(req: Request):
        if not lens.latest():
            return {"empty": True}
        return lens.forecast(req.int_arg("days", 60, 7, 365))

    def insights(req: Request):
        if not lens.latest():
            return {"empty": True}
        i = lens.insights(req.arg("month"))
        i.pop("summary", None)
        return i

    def status(req: Request):
        s = lens.status()
        s["balances"] = [{**b, "day": b["day"].isoformat()} for b in s["balances"]]
        return s

    app.route("GET", "api/overview", overview)
    app.route("GET", "api/transactions", transactions)
    app.route("POST", "api/transactions/{id}/category", set_category)
    app.route("GET", "api/categories", categories)
    app.route("GET", "api/subscriptions", subscriptions)
    app.route("GET", "api/budgets", budgets)
    app.route("POST", "api/budgets", save_budget)
    app.route("POST", "api/import", do_import)
    app.route("POST", "api/import-path", import_path)
    app.route("POST", "api/export", export)
    app.route("GET", "api/forecast", forecast)
    app.route("GET", "api/insights", insights)
    app.route("GET", "api/status", status)
