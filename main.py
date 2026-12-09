"""Money Lens: the composition root. build(cfg) wires the ledger, the categoriser, the AGI client, the tools and the page."""

import datetime as dt
from pathlib import Path
from typing import Callable, Optional

from kit import App, Config, HttpAgi, Store, ToolRegistry, serve

from app.categories import Categorizer
from app.ledger import MIGRATIONS, Ledger
from app.lens import MoneyLens
from app.pages import add_routes
from app.tools import all_tools

INSTRUCTIONS = ("Money Lens reads bank exports on this computer and answers with facts about the person's money: "
                "spending by category, subscriptions, budgets and a balance forecast. Start with get_status; if it "
                "holds nothing, ask for a bank export and call import_statement. It never gives investment advice.")


def build(cfg: Config, agi=None, today: Optional[Callable[[], dt.date]] = None) -> App:
    store = Store(cfg.data_path("money.db"), MIGRATIONS)
    lens = MoneyLens(cfg, Ledger(store), agi if agi is not None else HttpAgi(cfg.agi_url, cfg.key),
                     Categorizer(), today or dt.date.today)
    app = App(cfg, ToolRegistry(all_tools(lens)), instructions=INSTRUCTIONS)
    app.lens = lens
    app.page(Path(__file__).resolve().parent / "ui", subtitle="Your bank exports, read on this computer")
    add_routes(app, lens)
    return app


if __name__ == "__main__":
    serve(build(Config.from_env()))
