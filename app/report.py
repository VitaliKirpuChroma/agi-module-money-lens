"""Files people keep: a CSV of transactions (opens in any spreadsheet) and
a self-contained HTML monthly report with inline SVG bars, made to print
or share; nothing in it loads from the internet."""

import csv
import html
from pathlib import Path
from typing import Dict, List, Sequence

from .amounts import money
from .analysis import NOT_ADVICE
from .ledger import Txn
from .recurring import Recurring

STYLE = """
body{font:14px/1.5 system-ui,Segoe UI,sans-serif;color:#1f2328;max-width:860px;margin:32px auto;padding:0 20px}
h1{font-size:22px;margin:0}h2{font-size:16px;margin:28px 0 8px;border-bottom:1px solid #dde1e6;padding-bottom:4px}
.sub{color:#6b7280;margin:4px 0 20px}.tiles{display:flex;gap:12px;flex-wrap:wrap}
.tile{flex:1;min-width:160px;border:1px solid #dde1e6;border-radius:8px;padding:12px}
.tile b{display:block;font-size:22px;font-variant-numeric:tabular-nums}.tile span{color:#6b7280;font-size:12px}
table{width:100%;border-collapse:collapse;font-size:13px}th,td{padding:5px 8px;border-bottom:1px solid #eceef2;text-align:left}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}.up{color:#cf222e}.down{color:#2f8a1e}
.note{color:#6b7280;font-size:12px;margin-top:28px}
"""


def write_csv(path: Path, txns: Sequence[Txn], labels) -> None:
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "date", "account", "amount", "currency", "category", "merchant", "description"])
        for t in txns:
            w.writerow([t.id, t.day.isoformat(), t.account, f"{t.cents / 100:.2f}", t.currency, labels(t.category),
                        t.merchant, t.description])


def _bars(rows: List[Dict], currency: str) -> str:
    rows = [r for r in rows if r["spent"] > 0][:12]
    if not rows:
        return "<p>No spending in this period.</p>"
    top = max(r["spent"] for r in rows)
    height = 26 * len(rows)
    parts = [f'<svg viewBox="0 0 800 {height}" width="100%" role="img" aria-label="Spending by category">']
    for i, r in enumerate(rows):
        y = i * 26
        width = max(2, int(480 * r["spent"] / top))
        parts.append(f'<text x="0" y="{y + 17}" font-size="13">{html.escape(r["label"])}</text>'
                     f'<rect x="170" y="{y + 5}" width="{width}" height="16" rx="3" fill="#2b6fd6"/>'
                     f'<text x="{176 + width}" y="{y + 17}" font-size="12" fill="#4c5562">{html.escape(money(r["spent"], currency))}</text>')
    parts.append("</svg>")
    return "".join(parts)


def write_html(path: Path, summary: Dict, insights: Dict, recurring: Sequence[Recurring], top: List[Dict]) -> None:
    cur = summary["currency"]
    esc = html.escape
    p = summary["period"]
    rate = f'{summary["savings_rate"]}%' if summary["savings_rate"] is not None else "n/a"
    out = [f"<!doctype html><html lang=en><meta charset=utf-8><title>Money Lens report {esc(p['label'])}</title>",
           f"<style>{STYLE}</style><h1>Money report {esc(p['label'])}</h1>",
           f"<p class=sub>{esc(p['start'])} to {esc(p['last'])} · {summary['count']} transactions · amounts in {esc(cur)}</p>",
           "<div class=tiles>"]
    for value, name in ((summary["income"], "Income"), (summary["spending"], "Spending"), (summary["net"], "Net"),):
        out.append(f"<div class=tile><b>{esc(money(value, cur))}</b><span>{name}</span></div>")
    out.append(f"<div class=tile><b>{esc(rate)}</b><span>Kept of income</span></div></div>")
    out.append("<h2>Spending by category</h2>" + _bars(summary["categories"], cur))
    out.append("<table><tr><th>Category<th class=n>Spent<th class=n>Share<th class=n>Previous<th class=n>Change")
    for r in summary["categories"]:
        cls = "up" if r["change"] > 0 else "down" if r["change"] < 0 else ""
        pct = f' ({r["change_pct"]:+d}%)' if r["change_pct"] is not None else ""
        out.append(f"<tr><td>{esc(r['label'])}<td class=n>{esc(money(r['spent'], cur))}<td class=n>{r['share']}%"
                   f"<td class=n>{esc(money(r['previous'], cur))}<td class='n {cls}'>{esc(money(r['change'], cur, True))}{pct}")
    out.append("</table>")
    if top:
        out.append("<h2>Where the money went</h2><table><tr><th>Merchant<th class=n>Payments<th class=n>Total")
        for m in top:
            out.append(f"<tr><td>{esc(m['name'])}<td class=n>{m['count']}<td class=n>{esc(money(m['total'], cur))}")
        out.append("</table>")
    subs = [r for r in recurring if r.active and r.cents < 0 and r.currency == cur]
    if subs:
        out.append(f"<h2>Recurring payments</h2><p>{len(subs)} active, "
                   f"{esc(money(sum(r.yearly for r in subs), cur))} a year.</p>")
        out.append("<table><tr><th>Name<th>Every<th class=n>Amount<th class=n>A year<th>Next")
        for r in subs[:25]:
            out.append(f"<tr><td>{esc(r.name)}<td>{r.cadence}<td class=n>{esc(money(-r.cents, cur))}"
                       f"<td class=n>{esc(money(r.yearly, cur))}<td>{r.next_due.isoformat()}")
        out.append("</table>")
    notes = []
    for c in insights["changes"][:3]:
        notes.append(f"{c['label']}: {money(c['change'], cur, True)} against {summary['previous_period']['label']}.")
    for u in insights["unusual"][:3]:
        notes.append(f"Unusual: {u['description'][:60]} {money(-u['amount'], cur)} on {u['date']} "
                     f"(typical {money(u['typical'], cur)}).")
    if insights["fees"]["total"]:
        notes.append(f"Bank fees and interest: {money(insights['fees']['total'], cur)} in {insights['fees']['count']} charges.")
    for d in insights["duplicates"][:3]:
        notes.append(f"Possible duplicate: {d['description'][:60]} {money(-d['amount'], cur)} on {' and '.join(d['dates'])}.")
    for r in insights["price_rises"][:3]:
        notes.append(f"Price rise: {r['name']} from {money(r['from'], cur)} to {money(r['to'], cur)} on {r['date']}.")
    if notes:
        out.append("<h2>Worth a look</h2><ul>" + "".join(f"<li>{esc(n)}</li>" for n in notes) + "</ul>")
    out.append(f"<p class=note>Made by Money Lens on your own computer from your bank exports. {esc(NOT_ADVICE)}</p>")
    Path(path).write_text("\n".join(out), encoding="utf-8")
