"""Отчёт по товарам из фидов, которые не удалось сопоставить с каталогом (docs/prices/catalog.json).

Нужен, чтобы пополнять синонимы: файл pricing/unmatched_items.txt читается глазами, unmatched_items.json — для скриптов.
В реальном фиде десятки тысяч товаров и почти все не имеют отношения к рецептам, поэтому сверху идут «кандидаты»:
названия, у которых есть общие слова с ингредиентами каталога."""
from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from .catalog import Catalog
from .normalize import norm

HERE = Path(__file__).resolve().parent
REPORT_JSON = HERE / "unmatched_items.json"
REPORT_TXT = HERE / "unmatched_items.txt"
OTHER_SAMPLE = 300          # сколько «непохожих» названий оставить в JSON как пример
REASONS = {"no_pack": "нет фасовки в названии", "basis_mismatch": "мера не совпадает с каталогом"}


def _tokens(text: str) -> set[str]:
    """Слова от 4 букв, обрезанные до 5 символов: «филе», «цыпле», «груд» — чтобы ловить разные формы слова."""
    return {w[:5] for w in re.findall(r"[a-zа-я]{4,}", norm(text))}


class Suggester:
    def __init__(self, catalog: Catalog):
        self.index = defaultdict(set)
        for name, spec in catalog.items.items():
            for text in [name, *spec.get("aliases", [])]:
                for t in _tokens(text):
                    self.index[t].add(name)

    def suggest(self, title: str, limit: int = 3) -> list[str]:
        votes = Counter(name for t in _tokens(title) for name in self.index.get(t, ()))
        return [name for name, _ in votes.most_common(limit)]


class Report:
    """Копит нераспознанные и непригодные товары по всем городам и магазинам, потом записывает файлы."""

    def __init__(self, catalog: Catalog):
        self.suggester = Suggester(catalog)
        self.unmatched = {}      # title -> {count, stores, cities, price, url}
        self.unusable = []       # {title, store, city, reason, ingredient}

    def add_unmatched(self, offers, city: str) -> None:
        for o in offers:
            e = self.unmatched.setdefault(o.title, {"count": 0, "stores": set(), "cities": set(), "price": o.price})
            e["count"] += 1
            e["stores"].add(o.store)
            e["cities"].add(city)

    def add_unusable(self, pairs, city: str) -> None:
        for o, reason in pairs:
            self.unusable.append({"title": o.title, "store": o.store, "city": city, "reason": reason, "ingredient": o.ingredient})

    def write(self, today, json_path: Path = REPORT_JSON, txt_path: Path = REPORT_TXT) -> dict:
        candidates, others = [], []
        for title, e in self.unmatched.items():
            row = {"title": title, "count": e["count"], "stores": sorted(e["stores"]), "cities": sorted(e["cities"]),
                   "price": e["price"], "suggest": self.suggester.suggest(title)}
            (candidates if row["suggest"] else others).append(row)
        candidates.sort(key=lambda r: (-r["count"], r["title"]))
        others.sort(key=lambda r: r["title"])
        data = {
            "generated": today.isoformat(),
            "summary": {"unmatched_total": len(self.unmatched), "candidates": len(candidates),
                        "others": len(others), "unusable": len(self.unusable)},
            "candidates": candidates,
            "unusable": self.unusable,
            "others_sample": [r["title"] for r in others[:OTHER_SAMPLE]],
        }
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

        s = data["summary"]
        lines = [
            f"Товары из фидов, не найденные в каталоге — {today.isoformat()}",
            f"Не опознано: {s['unmatched_total']}. Похожи на ингредиенты: {s['candidates']}. Опознаны, но не пригодны: {s['unusable']}.",
            "", "== КАНДИДАТЫ: добавьте подходящее название в aliases нужного ингредиента (docs/prices/catalog.json) ==",
        ]
        lines += [f"{r['title']}  →  {', '.join(r['suggest'])}   [{', '.join(r['stores'])}]" for r in candidates] or ["(нет)"]
        lines += ["", "== ОПОЗНАНЫ, НО НЕ ПРИГОДНЫ ДЛЯ СРАВНЕНИЯ =="]
        lines += [f"[{REASONS[u['reason']]}] {u['title']}  ({u['ingredient']}, {u['store']}, {u['city']})" for u in self.unusable] or ["(нет)"]
        lines += ["", f"== ОСТАЛЬНЫЕ: {s['others']} названий, на ингредиенты не похожи (первые {OTHER_SAMPLE} в JSON) =="]
        txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return data["summary"]
