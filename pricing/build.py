"""Собирает docs/prices/<город>.json и docs/prices/cities.json из источников, описанных в конфиге.

Запуск:  python -m pricing.build pricing/sources.json
Формат конфига — см. pricing/sources.example.json."""
from __future__ import annotations

import json
import sys
from datetime import date
from pathlib import Path

from .adapters.base import PriceSource
from .adapters.json_feed import JsonFeedSource
from .adapters.receipts import ReceiptPriceSource
from .adapters.yml_feed import YmlFeedSource
from .aggregate import attach_ingredients, crowd_aggregate, merge_by_priority
from .catalog import Catalog

OUT_DIR = Path(__file__).resolve().parent.parent / "docs" / "prices"


def make_source(cfg: dict) -> PriceSource:
    kind = cfg["type"]
    if kind == "yml":
        return YmlFeedSource(cfg["store"], cfg["location"], cfg.get("headers"))
    if kind == "json":
        return JsonFeedSource(cfg["store"], cfg["location"], cfg["mapping"], cfg.get("headers"))
    if kind == "receipts":
        return ReceiptPriceSource.from_file(cfg["location"])
    raise ValueError(f"Неизвестный тип источника: {kind}")


def build_city(city: dict, catalog: Catalog, today: date) -> dict:
    offers, report = [], {}
    for cfg in city["sources"]:
        got = list(make_source(cfg).fetch())
        matched, unmatched = attach_ingredients(got, catalog)
        if cfg["type"] == "receipts":
            matched = crowd_aggregate(matched, today)
        report[f'{cfg["type"]}:{cfg["store"]}'] = {"получено": len(got), "в каталоге": len(matched), "не опознано": len(unmatched)}
        offers += matched
    offers = merge_by_priority(offers)
    data = {
        "city": city["id"], "name": city["name"], "demo": False, "currency": "RUB",
        "generated": today.isoformat(), "stores": city["stores"],
        "offers": [o.to_dict() for o in sorted(offers, key=lambda o: (o.store, o.ingredient or "", o.title))],
    }
    return data, report


def main(config_path: str, out_dir: Path = OUT_DIR, today: date | None = None) -> None:
    today = today or date.today()
    config = json.loads(Path(config_path).read_text(encoding="utf-8"))
    catalog = Catalog.load()
    out_dir.mkdir(parents=True, exist_ok=True)
    cities = []
    for city in config["cities"]:
        data, report = build_city(city, catalog, today)
        (out_dir / f'{city["id"]}.json').write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        cities.append({"id": city["id"], "name": city["name"], "stores": [s["id"] for s in city["stores"]]})
        print(city["name"], "—", len(data["offers"]), "предложений", report)
    (out_dir / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Использование: python -m pricing.build pricing/sources.json")
    main(sys.argv[1])
