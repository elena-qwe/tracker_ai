"""Генерирует ДЕМО-данные docs/prices/<город>.json, пока нет настоящего фида или чеков.

Это не цены магазинов. Реальные категории продуктов и реалистичные названия фасовок, но цены получены
из условной базовой цены по формуле (город × магазин × случайный разброс). Во всех файлах стоит demo: true,
а в приложении показывается соответствующая плашка. Запуск:  python -m pricing.make_demo [--out папка] [--catalog catalog.json]"""
from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path

from .catalog import Catalog

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "prices"
BASE_DATE = date(2026, 12, 22)

CITIES = [
    {"id": "moscow", "name": "Москва", "factor": 1.04},
    {"id": "spb", "name": "Санкт-Петербург", "factor": 1.00},
    {"id": "nnov", "name": "Нижний Новгород", "factor": 0.93},
]
STORES = [
    {"id": "pyaterochka", "name": "Пятёрочка", "factor": 1.00, "skip": 0.0},
    {"id": "spar", "name": "SPAR", "factor": 1.07, "skip": 0.06},
]

# ингредиент: (условная цена за кг / л / шт, [фасовки: граммы / мл / штуки])
PRICES = {
    "Куриное филе": (520, [700, 1000]), "Фарш куриный": (380, [500]), "Фарш говяжий": (780, [400, 500]),
    "Говядина на кости": (560, [1000]), "Свинина (шея)": (560, [700, 1000]), "Филе трески": (780, [400, 600]),
    "Филе лосося": (1700, [300, 500]), "Креветки очищенные": (1300, [400, 500]), "Тунец консервированный": (750, [185]),
    "Картофель": (55, [1000, 2000]), "Морковь": (50, [1000]), "Лук репчатый": (45, [1000]), "Чеснок": (380, [100]),
    "Шампиньоны": (330, [400, 500]), "Перец болгарский": (330, [500]), "Кабачок": (120, [1000]),
    "Баклажан": (180, [1000]), "Помидоры": (240, [500, 1000]), "Огурцы": (190, [500, 1000]),
    "Капуста белокочанная": (45, [1000, 2000]), "Свёкла": (45, [1000]), "Брокколи": (420, [300, 500]),
    "Тыква": (70, [1000]), "Лимон": (250, [250]), "Банан": (110, [1000]), "Авокадо": (600, [300]),
    "Укроп": (1500, [30, 50]), "Ягоды замороженные": (650, [300, 400]), "Горошек замороженный": (260, [400, 450]),
    "Сметана": (290, [180, 300]), "Сливки 20%": (520, [200, 480]), "Сыр твёрдый": (900, [200, 300]),
    "Молоко": (95, [900, 1000]), "Масло сливочное": (1100, [180, 200]), "Яйцо": (11, [10]), "Творог": (420, [200, 300]),
    "Йогурт натуральный": (220, [125, 500]), "Паста": (190, [400, 450]), "Спагетти": (190, [400, 450]),
    "Макароны": (150, [400, 450]), "Вермишель": (140, [400]), "Гречка": (130, [800, 900]), "Рис": (140, [800, 900]),
    "Чечевица красная": (220, [400, 500]), "Овсяные хлопья": (120, [400, 500]),
    "Томаты в собственном соку": (330, [400]), "Фасоль консервированная": (380, [400]),
    "Томатная паста": (400, [270]), "Соевый соус": (480, [150, 250]), "Сухари панировочные": (300, [200]),
    "Мука": (70, [1000, 2000]), "Сахар": (80, [1000]), "Гранола": (600, [300]), "Хлеб": (110, [400, 600]),
    "Лаваш": (30, [2, 3]),
}
DESCRIPTORS = {"Молоко": "3,2%", "Сметана": "20%", "Творог": "5%", "Яйцо": "С1"}


def fmt_pack(name: str, basis: str, pack: int, rng: random.Random) -> str:
    if basis == "pcs":
        return f"{pack} шт"
    if name == "Йогурт натуральный" and pack == 500:
        return "4 x 125 г"  # многоштучная упаковка: проверяет разбор «N x M г»
    if basis == "kg":
        return f"{pack // 1000} кг" if pack % 1000 == 0 else f"{pack} г"
    if pack % 1000 == 0:
        return f"{pack // 1000} л"
    return rng.choice([f"{pack} мл", f"{str(pack / 1000).replace('.', ',')} л"])


def build_city(city: dict, catalog: Catalog) -> dict:
    offers = []
    for store in STORES:
        for name, (base, packs) in PRICES.items():
            spec = catalog.items[name]
            rng = random.Random(f"{city['id']}|{store['id']}|{name}")
            if rng.random() < store["skip"]:
                continue  # в этом магазине товара «нет»: проверяет сравнение неполных корзин
            alias_titles = [a[:1].upper() + a[1:] for a in spec["aliases"]]
            for i, pack in enumerate(packs):
                if i > 0 and rng.random() > 0.7:
                    continue
                unit_price = base * city["factor"] * store["factor"] * rng.uniform(0.88, 1.12)
                amount = pack if spec["basis"] == "pcs" else pack / 1000
                raw = unit_price * amount
                price = round(raw) - 0.1 if raw >= 10 else round(raw, 1)
                title = " ".join(x for x in [rng.choice([name] + alias_titles), DESCRIPTORS.get(name, ""),
                                             fmt_pack(name, spec["basis"], pack, rng)] if x)
                assert catalog.match(title) == name, (title, name)  # демо-названия обязаны опознаваться по каталогу
                offer = {"store": store["id"], "title": title, "price": price,
                         "updated": (BASE_DATE - timedelta(days=rng.randint(0, 17))).isoformat(), "source": "demo"}
                if rng.random() < 0.5:  # у части предложений ингредиент и фасовка не заданы: их определит приложение
                    offer["ingredient"] = name
                    unit = {"kg": "g", "l": "ml", "pcs": "pcs"}[spec["basis"]]
                    offer["pack"] = {"value": pack, "unit": unit}
                offers.append(offer)
    return {
        "city": city["id"], "name": city["name"], "demo": True, "currency": "RUB",
        "notice": "ДЕМО-ДАННЫЕ: цены условные и не взяты из магазинов. Заменятся, когда подключат фид или чеки.",
        "generated": BASE_DATE.isoformat(),
        "stores": [{"id": s["id"], "name": s["name"]} for s in STORES],
        "offers": offers,
    }


def main(out_dir: Path = OUT_DIR, catalog_path: Path | None = None) -> None:
    catalog = Catalog.load(catalog_path) if catalog_path else Catalog.load()
    missing = set(catalog.items) - set(PRICES)
    assert not missing, f"Нет демо-цен для: {missing}"
    out_dir.mkdir(parents=True, exist_ok=True)
    for city in CITIES:
        data = build_city(city, catalog)
        (out_dir / f"{city['id']}.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(city["name"], len(data["offers"]), "предложений")
    cities = [{"id": c["id"], "name": c["name"], "stores": [s["id"] for s in STORES]} for c in CITIES]
    (out_dir / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Демо-данные цен (не цены магазинов)")
    ap.add_argument("--out", type=Path, default=OUT_DIR, help="куда писать файлы городов (по умолчанию docs/prices)")
    ap.add_argument("--catalog", type=Path, help="путь к catalog.json (по умолчанию docs/prices/catalog.json)")
    a = ap.parse_args()
    main(a.out, a.catalog)
