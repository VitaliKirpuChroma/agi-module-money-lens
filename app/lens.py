"""MoneyLens: the one service the tools and the page use. It imports
statements (categorising and deduplicating them), answers questions about
periods, budgets, recurring payments and the forecast, writes reports, and
tells the AGI about imports, exceeded budgets, new subscriptions and price
rises."""

import datetime as dt
import re
import time
from collections import Counter
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence

from kit import Config, ToolError

from . import analysis, report
from .amounts import money
from .categories import Categorizer, clean_category, ordered_rules
from .forecast import forecast
from .importers import EXTENSIONS, Statement, read_statement
from .ledger import Ledger, Txn
from .normalize import label, merchant, normalise
from .periods import Period, month_of, previous, resolve
from .recurring import Recurring, detect


def describe_layout(statement: Statement) -> str:
    lay = statement.layout
    fmt = statement.format.upper()
    if statement.format in ("csv", "tsv", "xlsx"):
        heads = lay.get("headers") or []
        name = lambda i: (heads[int(i)] if int(i) < len(heads) and heads[int(i)] else f"column {int(i) + 1}")
        cols = lay.get("columns", {})
        parts = [fmt]
        if lay.get("delimiter"):
            parts.append("delimiter " + {"\t": "tab", ",": "comma", ";": "semicolon", "|": "pipe"}.get(lay["delimiter"], lay["delimiter"]))
        if lay.get("encoding"):
            parts.append(lay["encoding"])
        parts.append(f"header on line {lay['header_row'] + 1}" if lay.get("header_row", -1) >= 0 else "no header")
        parts.append(f"date={name(cols['date'])} ({lay.get('date_order')})")
        if "amount" in cols:
            parts.append(f"amount={name(cols['amount'])}" + (f" signed by {name(cols['indicator'])}" if "indicator" in cols else ""))
        else:
            parts.append("debit=" + (name(cols["debit"]) if "debit" in cols else "-") + " credit=" + (name(cols["credit"]) if "credit" in cols else "-"))
        parts.append(f"decimal '{lay.get('decimal')}'")
        if lay.get("description"):
            parts.append("description=" + " + ".join(name(i) for i in lay["description"]))
        for role in ("currency", "balance", "account"):
            if role in cols:
                parts.append(f"{role}={name(cols[role])}")
        return ", ".join(parts)
    if statement.format == "qif":
        return f"QIF, dates {lay.get('date_order')}, decimal '{lay.get('decimal')}'"
    return f"{fmt} ({lay.get('encoding', 'xml')})"


class MoneyLens:
    def __init__(self, cfg: Config, ledger: Ledger, agi, categorizer: Optional[Categorizer] = None,
                 today: Callable[[], dt.date] = dt.date.today):
        self.cfg = cfg
        self.ledger = ledger
        self.agi = agi
        self.cats = categorizer or Categorizer()
        self._today = today

    @property
    def home(self) -> str:
        return (self.cfg.setting("home_currency", "EUR")[:3] or "EUR").upper()

    @property
    def start_day(self) -> int:
        return int(max(1, min(28, self.cfg.number("month_start_day", 1))))

    def today(self) -> dt.date:
        return self._today()

    def label(self, category: str) -> str:
        return self.cats.label(category)

    def import_dir(self) -> Path:
        folder = self.cfg.setting("import_folder")
        if folder:
            return Path(folder).expanduser()
        downloads = Path.home() / "Downloads"
        return downloads if downloads.is_dir() else Path.home()

    def export_dir(self, override: str = "") -> Path:
        folder = override or self.cfg.setting("export_folder")
        if folder:
            path = Path(folder).expanduser()
            path.mkdir(parents=True, exist_ok=True)
            return path
        return self.cfg.out_dir()

    def import_path(self, path: str, account: str = "") -> List[Dict]:
        target = Path(path.strip().strip('"')).expanduser()
        if not target.is_absolute():
            target = self.import_dir() / target
        if target.is_dir():
            files = sorted(p for p in target.iterdir() if p.is_file() and p.suffix.lower() in EXTENSIONS)
            if not files:
                raise ToolError(f"{target} has no bank export files ({', '.join(EXTENSIONS)}).")
        elif target.is_file():
            files = [target]
        else:
            raise ToolError(f"There is no file or folder {target}. Give the full path of a CSV, XLSX, OFX/QFX, QIF or "
                            f"CAMT.053 export (relative paths are looked up in {self.import_dir()}).")
        reports = []
        for file in files[:50]:
            try:
                reports.append(self.import_bytes(file.name, file.read_bytes(), account))
            except ToolError as e:
                if len(files) == 1:
                    raise
                reports.append({"name": file.name, "error": str(e)})
        return reports

    def import_bytes(self, name: str, data: bytes, account: str = "") -> Dict:
        statement = read_statement(name, data, self.ledger)
        return self._ingest(statement, name, account.strip())

    def _ingest(self, statement: Statement, name: str, account: str) -> Dict:
        rules = ordered_rules(self.ledger.rules())
        rows = []
        for r in statement.rows:
            category, source = self.cats.categorize(r.description, r.cents, rules, r.hint)
            rows.append({
                "account": account or r.account or statement.account or "main", "day": r.day.isoformat(),
                "cents": r.cents, "currency": (r.currency or statement.currency or self.home).upper(),
                "description": r.description[:500], "merchant": merchant(r.description), "dkey": normalise(r.description),
                "category": category, "source": source, "balance": r.balance, "fitid": r.fitid,
            })
        added, skipped = self.ledger.add(rows, {"name": name, "format": statement.format,
                                                "signature": statement.signature,
                                                "account": account or statement.account or "main"})
        for acct, day, cents, currency in statement.balances:
            self.ledger.set_balance(account or acct or "main", day, cents, (currency or statement.currency or self.home).upper())
        new = self.ledger.by_ids(added[:5000]) if added else []
        days = [r["day"] for r in rows]
        result = {
            "name": name, "format": statement.format, "added": len(added), "skipped": skipped,
            "unreadable": statement.unreadable, "account": account or statement.account or "main",
            "first": min(days), "last": max(days), "layout": describe_layout(statement),
            "remembered": statement.remembered, "signature": statement.signature, "notes": list(statement.notes),
            "categories": dict(Counter(self.label(t.category) for t in new).most_common()),
            "uncategorised": sum(1 for t in new if t.category == "other"),
        }
        result["events"] = self._after_import(result, new)
        return result

    def _after_import(self, result: Dict, new: Sequence[Txn]) -> List[str]:
        sent: List[str] = []
        text = (f"Imported {result['added']} new transactions from {result['name']} "
                f"({result['skipped']} already known), {result['first']} to {result['last']}.")
        self.agi.event("import_done", text, key=result["signature"] or result["format"], name=result["name"])
        sent.append("import_done")
        if not new:
            return sent
        txns = self.ledger.txns()
        months = {month_of(t.day, self.start_day) for t in new}
        for period in sorted(months, key=lambda p: p.start):
            budgets = self.ledger.budgets(period.label)
            if not budgets:
                continue
            for row in analysis.budget_progress(txns, period, budgets, self.home, self.today(),
                                                self.cats.not_spending, self.label):
                key = f"budget:{row['category']}:{period.label}"
                if row["status"] == "over" and not self.ledger.seen(key):
                    self.ledger.mark(key)
                    self.agi.event("budget_exceeded",
                                   f"{row['label']} is over its {period.label} budget: {money(row['spent'], self.home)} "
                                   f"of {money(row['budget'], self.home)}.", key=row["category"], name=row["label"])
                    sent.append("budget_exceeded")
        latest = max(t.day for t in txns)
        told = 0
        for r in detect(txns, self.today()):
            if r.cents >= 0:
                continue
            key = "rec:" + r.key
            if r.active and r.kind == "subscription" and not self.ledger.seen(key):
                self.ledger.mark(key)
                if told < 5:
                    self.agi.event("new_subscription", f"New recurring payment: {r.name}, {money(-r.cents, r.currency)} "
                                   f"{r.cadence} ({money(r.yearly, r.currency)} a year), next on {r.next_due.isoformat()}.",
                                   key=r.merchant, name=r.name)
                    sent.append("new_subscription")
                    told += 1
            for day, old, new_amount in r.changes:
                rise = f"rise:{r.key}:{day.isoformat()}"
                if new_amount > old and not self.ledger.seen(rise):
                    self.ledger.mark(rise)
                    if (latest - day).days <= 120:
                        self.agi.event("price_increase", f"{r.name} went up from {money(old, r.currency)} to "
                                       f"{money(new_amount, r.currency)} on {day.isoformat()} "
                                       f"(+{money((new_amount - old) * r.per_year, r.currency)} a year).",
                                       key=r.merchant, name=r.name)
                        sent.append("price_increase")
        return sent

    def latest(self) -> Optional[dt.date]:
        return self.ledger.latest_day()

    def period(self, text: str = "") -> Period:
        return resolve(text, self.today(), self.latest(), self.start_day)

    def currency(self, txns: Sequence[Txn]) -> str:
        return analysis.main_currency(txns, self.home)

    def require_data(self) -> None:
        if not self.ledger.latest_day():
            raise ToolError("No transactions yet. Call import_statement with the path of a bank export "
                            "(CSV, XLSX, OFX/QFX, QIF or CAMT.053), or drop the file on Money Lens's page.")

    def summary(self, period_text: str = "") -> Dict:
        self.require_data()
        period = self.period(period_text)
        txns = self.ledger.txns(previous(period, self.start_day).start, period.end)
        return analysis.summary(txns, period, previous(period, self.start_day), self.currency(txns),
                                self.cats.not_spending, self.label)

    def overview(self, month: str = "", months: int = 12) -> Dict:
        if not self.ledger.latest_day():
            return {"empty": True, "currency": self.home, "months": []}
        period = self.period(month)
        periods = [period]
        for _ in range(months - 1):
            periods.insert(0, previous(periods[0], self.start_day))
        txns = self.ledger.txns(previous(periods[0], self.start_day).start, period.end)
        currency = self.currency(txns)
        out = analysis.summary(txns, period, previous(period, self.start_day), currency, self.cats.not_spending, self.label)
        trend = analysis.trend(txns, periods, currency, self.cats.not_spending)
        while len(trend) > 2 and not (trend[0]["income"] or trend[0]["spending"]):
            trend.pop(0)
        out["trend"] = trend
        out["months"] = self.ledger.months()
        out["empty"] = False
        return out

    def search(self, *, text: str = "", category: str = "", period: str = "", date_from: str = "", date_to: str = "",
               min_amount: Optional[float] = None, max_amount: Optional[float] = None, direction: str = "all",
               account: str = "", sort: str = "newest", limit: int = 30, offset: int = 0):
        start = end = None
        if period:
            p = self.period(period)
            start, end = p.start, p.end
        try:
            if date_from:
                start = dt.date.fromisoformat(date_from)
            if date_to:
                end = dt.date.fromisoformat(date_to) + dt.timedelta(days=1)
        except ValueError:
            raise ToolError("date_from and date_to are dates like 2026-11-30.") from None
        cat = clean_category(category) if category else ""
        return self.ledger.search(start=start, end=end, text=text.strip(), category=cat, account=account,
                                  min_abs=round(min_amount * 100) if min_amount is not None else None,
                                  max_abs=round(max_amount * 100) if max_amount is not None else None,
                                  direction=direction, sort=sort, limit=limit, offset=offset)

    def categorize(self, category: str, match: str = "", ids: Sequence[int] = (), remember: bool = True) -> Dict:
        cat = clean_category(category)
        if len(cat) < 2:
            raise ToolError(f"'{category}' is not a usable category name. Known ones: {', '.join(self.cats.labels)}.")
        changed: List[int] = []
        pattern = ""
        if match:
            pattern = normalise(match)
            if len(pattern) < 2:
                raise ToolError(f"'{match}' has no words left once digits and signs are dropped; give a merchant name "
                                f"or a word from the descriptions, like 'netflix'.")
            if remember:
                self.ledger.set_rule(pattern, cat)
            changed = self.ledger.apply_rule(pattern, cat)
        if ids:
            found = [t.id for t in self.ledger.by_ids(list(ids)[:500])]
            missing = sorted(set(ids) - set(found))
            if missing and not found:
                raise ToolError(f"No transactions with ids {', '.join(map(str, missing[:10]))}. Find ids with search_transactions.")
            self.ledger.set_category(found, cat, "manual")
            changed += [i for i in found if i not in changed]
        if not match and not ids:
            raise ToolError("Give match (text found in descriptions, like 'netflix') or ids (from search_transactions).")
        return {"category": cat, "label": self.label(cat), "changed": len(changed), "rule": pattern if match and remember else "",
                "new_category": cat not in self.cats.labels}

    def recurring(self) -> List[Recurring]:
        return detect(self.ledger.txns(), self.today())

    def set_budget(self, category: str, amount: float, month: str = "") -> Dict:
        cat = clean_category(category)
        if len(cat) < 2:
            raise ToolError(f"'{category}' is not a category. Known ones: {', '.join(self.cats.labels)}.")
        if cat in self.cats.not_spending:
            raise ToolError(f"{self.label(cat)} is not spending, so it cannot have a budget. Pick a spending category.")
        key = "*"
        if month:
            if not re.fullmatch(r"\d{4}-\d{2}", month.strip()):
                raise ToolError("month is like 2026-12; leave it out for every month.")
            key = month.strip()
        self.ledger.set_budget(cat, key, round(amount * 100))
        return {"category": cat, "label": self.label(cat), "month": key, "cents": round(amount * 100)}

    def budgets(self, month: str = "") -> Dict:
        period = self.period(month or "latest") if self.latest() else month_of(self.today(), self.start_day)
        budgets = self.ledger.budgets(period.label)
        txns = self.ledger.txns(period.start, period.end)
        rows = analysis.budget_progress(txns, period, budgets, self.home, self.today(), self.cats.not_spending, self.label)
        return {"period": period, "rows": rows, "currency": self.home,
                "unbudgeted": [r for r in analysis.totals([t for t in txns if t.currency == self.home], self.cats.not_spending)["by_category"].items()
                               if r[0] not in budgets and r[1] > 0]}

    def forecast(self, days: int = 60, account: str = "", start_balance: Optional[float] = None) -> Dict:
        self.require_data()
        txns = self.ledger.txns()
        currency = self.currency(txns)
        today = self.today()
        balance: Optional[int] = None
        origin = today
        if start_balance is not None:
            balance = round(start_balance * 100)
            note = f"Starts from the balance you gave for today: {money(balance, currency)}."
        else:
            known = [b for b in self.ledger.balances() if b["currency"] == currency and (not account or b["account"] == account)]
            if known:
                balance = sum(b["cents"] for b in known)
                origin = max(b["day"] for b in known)
                note = (f"Starts from the last balance in your statements: {money(balance, currency)} "
                        f"(as of {origin.isoformat()}, {len(known)} account{'s' if len(known) > 1 else ''}).")
            else:
                note = ("No balance was found in your statements, so it starts at 0 today and shows the change. "
                        "Pass start_balance for real figures.")
        return forecast(txns, self.recurring(), today=today, days=days, currency=currency, start_balance=balance,
                        origin=origin, balance_note=note, excluded=("transfers",), account=account)

    def insights(self, period_text: str = "") -> Dict:
        self.require_data()
        period = self.period(period_text)
        txns = self.ledger.txns(period.start - dt.timedelta(days=400), period.end)
        return analysis.insights(txns, period, previous(period, self.start_day), self.currency(txns),
                                 self.cats.not_spending, self.label, self.recurring())

    def top_merchants(self, txns: Sequence[Txn], period: Period, currency: str, n: int = 10) -> List[Dict]:
        total: Counter = Counter()
        count: Counter = Counter()
        for t in txns:
            if period.contains(t.day) and t.cents < 0 and t.currency == currency and t.category not in self.cats.not_spending:
                total[t.merchant] -= t.cents
                count[t.merchant] += 1
        return [{"name": label(m), "total": c, "count": count[m]} for m, c in total.most_common(n)]

    def export(self, period_text: str = "", folder: str = "") -> Dict:
        self.require_data()
        period = self.period(period_text)
        out = self.export_dir(folder)
        txns = self.ledger.txns(previous(period, self.start_day).start, period.end)
        currency = self.currency(txns)
        in_period = [t for t in txns if period.contains(t.day)]
        stem = f"money-lens-{period.label.replace('..', '_to_').replace(' ', '-')}"
        csv_path, html_path = out / f"{stem}-transactions.csv", out / f"{stem}-report.html"
        report.write_csv(csv_path, in_period, self.label)
        s = analysis.summary(txns, period, previous(period, self.start_day), currency, self.cats.not_spending, self.label)
        report.write_html(html_path, s, self.insights(period_text), self.recurring(),
                          self.top_merchants(txns, period, currency))
        return {"csv": str(csv_path), "html": str(html_path), "count": len(in_period), "summary": s}

    def status(self) -> Dict:
        stats = self.ledger.stats()
        stats.update({"home_currency": self.home, "month_start_day": self.start_day, "import_folder": str(self.import_dir()),
                      "export_folder": self.cfg.setting("export_folder") or str(
                          self.cfg.work_dir / self.cfg.name if self.cfg.work_dir else self.cfg.data_dir / "files"),
                      "data": str(self.cfg.data_dir),
                      "keywords": self.cats.keyword_count(), "recent": self.ledger.recent_imports(),
                      "balances": self.ledger.balances(), "at": time.time()})
        return stats
