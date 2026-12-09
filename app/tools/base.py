"""What every Money Lens tool shares: the service it works on and the period parameter."""

from kit import Tool, string

from ..lens import MoneyLens
from ..periods import HELP

PERIOD = string("Which period: " + HELP + " Default latest (the month of your newest transaction).", default="latest")


class LensTool(Tool):
    def __init__(self, lens: MoneyLens):
        self.lens = lens
