"""Categorisation: the person's learned rules first (longest pattern wins),
then the category a QIF file carried, then the merchant keyword table in
data/merchants.json (whole-word phrases, most words then earliest wins,
weak keywords only when nothing else matched), else income or other by
sign."""

import json
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from .normalize import normalise, phrase_in, slug

TABLE = Path(__file__).resolve().parent / "data" / "merchants.json"
NOT_SPENDING_DEFAULT = ("income", "transfers", "savings")


class Categorizer:
    def __init__(self, path: Path = TABLE):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.labels: Dict[str, str] = {}
        self.not_spending = tuple(data.get("spending_excludes") or NOT_SPENDING_DEFAULT)
        self._index: Dict[str, List[Tuple[Tuple[str, ...], str, bool]]] = {}
        for category, spec in data["categories"].items():
            self.labels[category] = spec.get("label") or category.replace("_", " ").capitalize()
            for keyword in spec.get("keywords") or []:
                weak = keyword.startswith("~") or keyword.endswith("~")
                tokens = tuple(normalise(keyword.strip("~")).split())
                if tokens:
                    self._index.setdefault(tokens[0], []).append((tokens, category, weak))

    def label(self, category: str) -> str:
        return self.labels.get(category) or category.replace("_", " ").capitalize()

    def keyword_count(self) -> int:
        return sum(len(v) for v in self._index.values())

    def from_table(self, norm: str) -> Optional[str]:
        tokens = norm.split()
        best: Optional[Tuple] = None
        for i, token in enumerate(tokens):
            for words, category, weak in self._index.get(token, ()):
                if tuple(tokens[i:i + len(words)]) == words:
                    score = (weak, -len(words), i)
                    if best is None or score < best[0]:
                        best = (score, category)
        return best[1] if best else None

    def categorize(self, description: str, cents: int, rules: Sequence[Tuple[str, str]] = (),
                   hint: str = "") -> Tuple[str, str]:
        norm = normalise(description)
        for pattern, category in rules:
            if phrase_in(pattern, norm):
                return category, "rule"
        if hint and hint in self.labels and hint != "other":
            return hint, "file"
        found = self.from_table(norm)
        if found:
            return found, "table"
        return ("income" if cents > 0 else "other"), "default"


def clean_category(text: str) -> str:
    return slug(text)


def ordered_rules(rules: Sequence[Tuple[str, str]]) -> List[Tuple[str, str]]:
    return sorted(rules, key=lambda r: (-len(r[0]), r[0]))
