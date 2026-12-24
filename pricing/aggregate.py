"""Сопоставление с каталогом, агрегирование цен из чеков и слияние источников."""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from .catalog import Catalog
from .models import Offer
from .normalize import normalize_offer

# меньше число — выше приоритет: официальный фид надёжнее чеков, чеки надёжнее демо
SOURCE_PRIORITY = {"feed": 0, "receipts": 1, "demo": 2}
_PACK_UNIT = {"kg": "kg", "l": "l", "pcs": "pcs"}


def attach_ingredients(offers, catalog: Catalog):
    """Проставляет offer.ingredient. Возвращает (сопоставленные, несопоставленные)."""
    matched, unmatched = [], []
    for o in offers:
        o.ingredient = o.ingredient or catalog.match(o.title)
        (matched if o.ingredient else unmatched).append(o)
    return matched, unmatched


def split_usable(offers, catalog: Catalog):
    """Делит опознанные предложения на пригодные и непригодные для сравнения.

    Непригодные (приложение отбросило бы их молча, поэтому попадают в отчёт):
    no_pack        — в названии и параметрах нет фасовки, цену за кг/л/шт посчитать нельзя;
    basis_mismatch — мера не совпадает с мерой ингредиента в каталоге (например, цена за штуку у ингредиента в кг).
    Возвращает (пригодные, [(предложение, причина)])."""
    usable, unusable = [], []
    for o in offers:
        n = normalize_offer(o.title, o.price, o.pack)
        if n is None:
            unusable.append((o, "no_pack"))
        elif n["basis"] != catalog.items[o.ingredient]["basis"]:
            unusable.append((o, "basis_mismatch"))
        else:
            usable.append(o)
    return usable, unusable


def crowd_aggregate(offers, today: date, window_days: int = 21, outlier: float = 0.5, min_obs: int = 2):
    """Превращает отдельные цены из чеков в одну цену на (магазин, ингредиент).

    - берём только наблюдения за последние window_days дней;
    - считаем медиану цены за единицу и выбрасываем значения, отклоняющиеся от неё больше чем на outlier (50%);
    - публикуем цену, только если осталось не меньше min_obs наблюдений (защита от опечаток и накруток)."""
    groups = defaultdict(list)
    for o in offers:
        n = normalize_offer(o.title, o.price, o.pack)
        if n and o.ingredient and o.updated and date.fromisoformat(o.updated) >= today - timedelta(days=window_days):
            groups[(o.store, o.ingredient, n["basis"])].append((n["unit_price"], o.updated))
    result = []
    for (store, ingredient, basis), obs in groups.items():
        med = statistics.median(p for p, _ in obs)
        kept = [(p, d) for p, d in obs if abs(p - med) <= outlier * med]
        if len(kept) < min_obs:
            continue
        result.append(Offer(
            store=store, title=f"{ingredient} (по чекам)", price=round(statistics.median(p for p, _ in kept), 2),
            updated=max(d for _, d in kept), source="receipts", ingredient=ingredient,
            pack={"value": 1, "unit": _PACK_UNIT[basis]},
        ))
    return result


def merge_by_priority(offers):
    """На каждую пару (магазин, ингредиент) оставляет предложения только самого приоритетного источника."""
    best = {}
    for o in offers:
        k = (o.store, o.ingredient)
        best[k] = min(best.get(k, 99), SOURCE_PRIORITY.get(o.source, 50))
    return [o for o in offers if SOURCE_PRIORITY.get(o.source, 50) == best[(o.store, o.ingredient)]]
