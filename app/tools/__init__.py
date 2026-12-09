"""Money Lens's tools for the agent, each a small class over the MoneyLens service."""

from typing import List

from kit import Tool

from ..lens import MoneyLens
from .budgets import GetBudgets, SetBudget
from .importing import GetStatus, ImportStatement
from .planning import ExportReport, ForecastBalance, ListSubscriptions
from .reading import CategorizeTransactions, FindInsights, GetSummary, SearchTransactions


def all_tools(lens: MoneyLens) -> List[Tool]:
    return [cls(lens) for cls in (ImportStatement, GetSummary, SearchTransactions, CategorizeTransactions,
                                  ListSubscriptions, SetBudget, GetBudgets, ForecastBalance, FindInsights,
                                  ExportReport, GetStatus)]
