<p align="center">
  <a href="https://www.sinnon.net"><img src=".github/logo.svg" width="84" height="84" alt="SINNON.NET AGI"></a>
</p>

<h1 align="center">Money Lens</h1>

<p align="center"><b>Budgeting from your bank's export files, on your own computer: where your money goes, every subscription and price rise, budgets and a balance forecast. No bank login, no cloud.</b></p>

<p align="center">
  <a href="../../actions/workflows/ci.yml"><img src="../../actions/workflows/ci.yml/badge.svg" alt="Tests"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
  <a href="https://www.sinnon.net"><img src="https://img.shields.io/badge/for-SINNON.NET%20AGI-1f5fbf?logo=data:image/svg%2bxml;base64,PHN2ZyB4bWxucz0iaHR0cDovL3d3dy53My5vcmcvMjAwMC9zdmciIHZpZXdCb3g9IjAgMCAyNiAyNiI+PGRlZnM+PHJhZGlhbEdyYWRpZW50IGlkPSJjb3JlIiBjeD0iNTAlIiBjeT0iNTAlIiByPSI1MCUiPjxzdG9wIG9mZnNldD0iMCIgc3RvcC1jb2xvcj0iI2ZmZmZmZiIvPjxzdG9wIG9mZnNldD0iLjM1IiBzdG9wLWNvbG9yPSIjOWZkMGZmIi8+PHN0b3Agb2Zmc2V0PSIxIiBzdG9wLWNvbG9yPSIjNGQ5ZmZmIiBzdG9wLW9wYWNpdHk9IjAiLz48L3JhZGlhbEdyYWRpZW50PjwvZGVmcz48cGF0aCBmaWxsPSIjZTlmMWZmIiBzdHJva2U9IiMwMDAwMDAzZCIgc3Ryb2tlLXdpZHRoPSIuMzUiIHN0cm9rZS1saW5lam9pbj0icm91bmQiIGQ9Ik0xMyAuMyAyNCA2LjY1IDEzIDEzIDIgNi42NVoiLz48cGF0aCBmaWxsPSIjMGExNDI2IiBkPSJNMiAxOS4zNSAxMyAyNS43IDEzIDEzIDIgNi42NVoiLz48cGF0aCBmaWxsPSIjMWY1ZmJmIiBkPSJNMjQgMTkuMzUgMTMgMjUuNyAxMyAxMyAyNCA2LjY1WiIvPjxwYXRoIGZpbGw9Im5vbmUiIHN0cm9rZT0iIzRkOWZmZiIgc3Ryb2tlLXdpZHRoPSIuNyIgZD0iTTQuMiA5LjZ2Ni44TTYuNiAxMXY2LjhNOC45IDEyLjR2Ni44TTE3LjEgMTIuNHY2LjhNMTkuNCAxMXY2LjhNMjEuOCA5LjZ2Ni44IiBvcGFjaXR5PSIuNTUiLz48Y2lyY2xlIGN4PSIxMyIgY3k9IjEzIiByPSI1IiBmaWxsPSJ1cmwoI2NvcmUpIi8+PGNpcmNsZSBjeD0iMTMiIGN5PSIxMyIgcj0iMS42IiBmaWxsPSIjZmZmIi8+PC9zdmc+Cg==" alt="For SINNON.NET AGI"></a>
</p>

<p align="center">
  <a href="https://www.sinnon.net"><b>sinnon.net</b></a> ·
  <a href="https://www.sinnon.net/support">Request a module or a feature</a> ·
  <a href="https://www.sinnon.net/support">Something does not work</a>
</p>

<p align="center">
  <img src="docs/screenshot.png" width="900" alt="A month at a glance: where the money went, the trend, things worth a look and the next 60 days">
</p>

## What it does for you

Budgeting apps want your bank password and upload your history to their
servers, then charge you every month. Money Lens does the same job from the
export file your bank already lets you download, and nothing leaves your PC.

- **Drop in any bank export.** CSV or TSV from any bank and language, Excel
  (.xlsx), OFX/QFX, QIF and ISO 20022 CAMT.053. It works out the columns,
  the `1.234,56` or `1,234.56` style, the day/month order and the encoding by
  itself, and remembers each bank's layout. Overlapping exports are fine:
  rows it already has are skipped.
- **See where it goes.** Every transaction is filed into groceries, rent,
  eating out, transport, subscriptions and more from a table of about 1,800
  international and European merchants. Correct one and it learns the rule.
- **Catch subscriptions and price rises.** It finds what repeats weekly,
  monthly or yearly, what each costs a year, when it is due next, when the
  price went up, and old subscriptions you may have forgotten.
- **Stay inside budgets.** Monthly limits per category with progress and
  pace; your AGI hears when one goes over.
- **Know what is coming.** A 30 to 90 day balance forecast from your
  recurring payments and usual spending, with every assumption spelled out.
- **Spot the odd ones.** Unusual amounts, bank fees, possible double
  charges, and the biggest changes against last month.
- **Keep a report.** A one-page HTML monthly report and a clean CSV.

Money Lens gives facts from your own statements. It never gives financial or
investment advice.

## Try it

Ask your AGI:

- "Import the bank export in my Downloads folder and tell me where my money went last month."
- "Which subscriptions am I paying for, and did any get more expensive?"
- "Set a 400 euro grocery budget and tell me what my balance will look like in 60 days."

Or open **Money Lens** in the AGI's window and drop the file on the page.

## Tools

| Tool | What it does |
|---|---|
| `import_statement` | Imports a bank export (or a folder of them): detects the layout, categorises, skips rows already there. |
| `get_summary` | Income, spending and net for a period, by category, with the change against the period before. |
| `search_transactions` | Finds transactions by text, category, amount, direction and dates, paged. |
| `categorize_transactions` | Refiles transactions by text match (and remembers the rule) or by id. |
| `list_subscriptions` | Recurring payments: cadence, amount, yearly cost, next date, price rises, possibly forgotten. |
| `set_budget` | Sets or removes a monthly budget for a category. |
| `get_budgets` | Budget progress for a month, with the pace to month-end. |
| `forecast_balance` | Projects the balance 7 to 365 days ahead and lists its assumptions. |
| `find_insights` | Biggest changes, unusual transactions (z-score), fees, duplicate charges, price rises. |
| `export_report` | Writes the period's HTML report and transactions CSV to your report folder. |
| `get_status` | What is imported: accounts, date ranges, balances, imports, rules, settings. |

## Settings

| Setting | Default | What it is |
|---|---|---|
| Home currency | `EUR` | The currency summaries and budgets count. |
| Month starts on day | `1` | Your budget month's first day, like 25 if you are paid on the 25th. |
| Import folder | your Downloads | Where relative import paths are looked up. |
| Report folder | the AGI's work folder | Where reports and CSV exports go. |

## Events

| Event | When |
|---|---|
| `import_done` | A bank export was imported (rows added and skipped). |
| `budget_exceeded` | A category went over its monthly budget. |
| `new_subscription` | A new recurring subscription appeared. |
| `price_increase` | A subscription or bill got more expensive. |

Automations start on them as `agi.money_lens.<event>`.

## Privacy

Everything stays on your computer. Transactions, learned rules, budgets and
remembered bank layouts are kept in one SQLite file in the module's data
folder; reports go only where you tell it. It never connects to a bank or to
the internet, and sends nothing but the events above to your own AGI.

## Layout

```
main.py              composition root: build(cfg) wires the ledger, categoriser, tools and page
module.json          id, run, page, settings, events
kit/                 the SINNON.NET module kit (copied, not edited)
app/
  importers/         decode, tabular (CSV/TSV/XLSX columns), xlsx, ofx, qif, camt
  amounts.py         amounts in any notation, decimal-mark detection
  dates.py           date forms, day/month order from all rows
  normalize.py       description cleaning and merchant keys
  categories.py      rules, then the merchant table (data/merchants.json)
  ledger.py          SQLite: transactions with dedupe, layouts, rules, budgets, balances
  recurring.py       subscriptions, cadences, price changes
  analysis.py        summaries, budgets, insights
  forecast.py        the balance forecast
  report.py          HTML report and CSV
  lens.py            the service tools and page share; events
  pages.py           the page's JSON routes and the import route
  tools/             one class per tool
ui/                  app.js and app.css: the dashboard
tests/               unittest tests and fixture exports for every format
```

## Tests

```
python -m unittest -v
agi module check .
```

The tests use fixture files for every format (comma-decimal cp1252 CSV,
debit/credit columns, a headerless CSV, TSV, XLSX, OFX SGML and XML, QIF,
CAMT.053) and a recording stand-in for the AGI; nothing is sent anywhere.

## License

MIT, see `LICENSE`.
