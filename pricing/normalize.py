"""Приведение товаров к единой мере: цена за 1 кг, 1 л или 1 шт.

Та же логика реализована в docs/prices.js. Общие тестовые примеры лежат в tests/normalize_cases.json
и проверяются обоими тестами, чтобы Python и JS не разошлись.
"""
from __future__ import annotations

import re

# единица в тексте -> (базовая единица, множитель к базовой)
_UNITS = {
    "кг": ("g", 1000), "грамм": ("g", 1), "гр": ("g", 1), "г": ("g", 1),
    "литр": ("ml", 1000), "л": ("ml", 1000), "мл": ("ml", 1), "шт": ("pcs", 1),
}
_UNIT_RE = r"(кг|грамм|гр|г|мл|литр|л|шт)"
_NUM = r"(\d+(?:[.,]\d+)?)"
# «6 x 125 г», «2*500г»: x — латинская, русская «х», «×» или «*»
_MULTI = re.compile(rf"(?<![a-zа-я0-9])(\d+)\s*[xх×*]\s*{_NUM}\s*{_UNIT_RE}(?![a-zа-я])")
_SINGLE = re.compile(rf"(?<![a-zа-я0-9]){_NUM}\s*{_UNIT_RE}(?![a-zа-я])")

# явно заданная фасовка (pack.unit) -> (базовая единица, множитель)
_PACK_UNITS = {"g": ("g", 1), "kg": ("g", 1000), "ml": ("ml", 1), "l": ("ml", 1000), "pcs": ("pcs", 1)}
_BASIS = {"g": "kg", "ml": "l", "pcs": "pcs"}


def norm(text: str) -> str:
    """Нижний регистр, «ё» -> «е»: так сравниваем названия."""
    return str(text).lower().replace("ё", "е")


def _num(s: str) -> float:
    return float(s.replace(",", "."))


def parse_pack(title: str):
    """Достаёт фасовку из названия. Возвращает (значение, 'g'|'ml'|'pcs') или None."""
    t = norm(title)
    m = _MULTI.search(t)
    if m:
        base, mult = _UNITS[m.group(3)]
        return int(m.group(1)) * _num(m.group(2)) * mult, base
    m = _SINGLE.search(t)
    if m:
        base, mult = _UNITS[m.group(2)]
        return _num(m.group(1)) * mult, base
    return None


def normalize_offer(title: str, price: float, pack: dict | None = None):
    """Возвращает {'basis': 'kg'|'l'|'pcs', 'unit_price': ₽ за базовую единицу, 'pack_value', 'pack_unit'}
    или None, если фасовку определить нельзя (такой товар нельзя сравнивать)."""
    if pack and pack.get("unit") in _PACK_UNITS and pack.get("value"):
        base, mult = _PACK_UNITS[pack["unit"]]
        value = float(pack["value"]) * mult
    else:
        parsed = parse_pack(title)
        if not parsed:
            return None
        value, base = parsed
    if value <= 0 or price is None or price <= 0:
        return None
    per = 1000 if base in ("g", "ml") else 1  # цена за 1 кг/1 л = цена / граммы * 1000
    return {
        "basis": _BASIS[base],
        "unit_price": round(price / value * per, 2),
        "pack_value": value,
        "pack_unit": base,
    }
