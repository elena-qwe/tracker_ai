"""Каталог ингредиентов (docs/prices/catalog.json) и сопоставление названий товаров с ингредиентами."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .normalize import norm

DEFAULT_CATALOG = Path(__file__).resolve().parent.parent / "docs" / "prices" / "catalog.json"


class Catalog:
    def __init__(self, data: dict):
        self.items = {k: v for k, v in data.items() if not k.startswith("_")}
        # (длина алиаса, регулярка, ингредиент): длинный алиас побеждает («томатная паста» важнее «паста»)
        rules = []
        for name, spec in self.items.items():
            for alias in spec.get("aliases", []) + [name]:
                a = norm(alias)
                rules.append((len(a), re.compile(r"(?<![a-zа-я0-9])" + re.escape(a)), name))
        self._rules = sorted(rules, key=lambda r: -r[0])

    @classmethod
    def load(cls, path: Path | str = DEFAULT_CATALOG) -> "Catalog":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    def match(self, title: str) -> str | None:
        t = norm(title)
        for _, rx, name in self._rules:
            if rx.search(t):
                return name
        return None
