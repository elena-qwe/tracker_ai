"""Собирает docs/prices/<город>.json и docs/prices/cities.json из источников.

Запуск:  python3 -m pricing.build [путь/к/конфигу.json] [--out папка] [--catalog catalog.json]

Откуда берутся адреса фидов (приоритет сверху вниз):
  1. FEED_<МАГАЗИН>_<ГОРОД>_URL — фид магазина для одного города, например FEED_SPAR_MOSCOW_URL;
  2. FEED_<МАГАЗИН>_URL         — общий фид магазина, например FEED_PYATEROCHKA_URL, FEED_SPAR_URL;
  3. поле location в конфиге (pricing/sources.json).
Если у источника в конфиге задано "env": "pyaterochka_manual", вместо названия магазина в именах берётся оно
(FEED_PYATEROCHKA_MANUAL_MOSCOW_URL). Значение переменной — адрес, путь к файлу или сам JSON (начинается с { или [).
Конфиг: аргумент командной строки → pricing/sources.json → pricing/sources.example.json (в нём нет адресов,
структура городов и магазинов берётся оттуда, а адреса из переменных окружения). Токены из адресов в вывод не попадают.

Сбои не стирают данные: если фид магазина не загрузился, его прежние цены остаются в файле города (дата обновления у них
старая, и приложение пометит их как устаревшие). Если ни одной цены не получено, а файл города уже есть, он не перезаписывается.
Код возврата: 1, если какой-то фид не удалось загрузить; 0 — всё хорошо или фиды просто не настроены.
Отчёт о нераспознанных товарах: pricing/unmatched_items.txt и .json."""
from __future__ import annotations

import json
import os
import re
import sys
from datetime import date
from pathlib import Path

from .adapters.base import FeedError, PriceSource
from .adapters.json_feed import JsonFeedSource
from .adapters.receipts import ReceiptPriceSource
from .adapters.yml_feed import YmlFeedSource
from .aggregate import attach_ingredients, crowd_aggregate, merge_by_priority, split_usable
from .catalog import Catalog
from .models import is_inline_json
from .report import Report

HERE = Path(__file__).resolve().parent
OUT_DIR = HERE.parent / "docs" / "prices"
CONFIG_PATH = HERE / "sources.json"
EXAMPLE_PATH = HERE / "sources.example.json"


def env_name(*parts: str) -> str:
    """('spar', 'moscow') -> FEED_SPAR_MOSCOW_URL; ('pyaterochka',) -> FEED_PYATEROCHKA_URL."""
    return "FEED_" + "_".join(re.sub(r"[^A-Z0-9]+", "_", p.upper()).strip("_") for p in parts) + "_URL"


def resolve_location(cfg: dict, city_id: str, env) -> tuple[str | None, str | None]:
    """Возвращает (адрес фида, откуда взят). Откуда — только название источника, без самого адреса."""
    if cfg.get("type", "yml") != "receipts":  # чеки лежат в локальном файле, переменные окружения к ним не относятся
        base = cfg.get("env") or cfg["store"]  # "env" нужен, когда у магазина несколько источников и им нужны разные переменные
        for name in (env_name(base, city_id), env_name(base)):
            value = (env.get(name) or "").strip()
            if value:
                return value, f"переменная {name}"
    if cfg.get("location"):
        return cfg["location"], "конфиг"
    return None, None


def make_source(cfg: dict, location: str) -> PriceSource:
    kind = cfg.get("type", "yml")
    if kind == "yml":
        return YmlFeedSource(cfg["store"], location, cfg.get("headers"))
    if kind == "json":
        return JsonFeedSource(cfg["store"], location, cfg["mapping"], cfg.get("headers"))
    if kind == "receipts":
        return ReceiptPriceSource.from_file(location)
    raise ValueError(f"Неизвестный тип источника: {kind}")


def describe_error(e: Exception) -> str:
    # FeedError уже без токена в адресе; для остальных исключений берём только тип, их текст может содержать адрес
    return str(e) if isinstance(e, FeedError) else type(e).__name__


def load_config(path: str | Path | None = None) -> tuple[dict, Path]:
    p = Path(path) if path else (CONFIG_PATH if CONFIG_PATH.exists() else EXAMPLE_PATH)
    return json.loads(p.read_text(encoding="utf-8")), p


def read_previous(path: Path) -> list[dict]:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("offers", [])
    except (OSError, ValueError):
        return []


def build_city(city: dict, catalog: Catalog, today: date, previous: list[dict], env, report: Report):
    """Возвращает (данные города, список статусов источников, число ошибок)."""
    offers, errored, statuses = [], set(), []
    for cfg in city["sources"]:
        label = f'{cfg.get("type", "yml")}:{cfg["store"]}'
        location, origin = resolve_location(cfg, city["id"], env)
        if not location:
            statuses.append((label, "пропущен", "адрес фида не задан"))
            continue
        if not (is_inline_json(location) or location.startswith(("http://", "https://")) or Path(location).exists()):
            statuses.append((label, "пропущен", f"файл не найден: {location}"))
            continue
        try:
            got = list(make_source(cfg, location).fetch())
        except Exception as e:  # noqa: BLE001 — сбой одного фида не должен ронять сборку остальных
            errored.add(cfg["store"])
            statuses.append((label, "ОШИБКА", describe_error(e)))
            continue
        matched, unmatched = attach_ingredients(got, catalog)
        usable, unusable = split_usable(matched, catalog)
        if cfg.get("type") == "receipts":
            usable = crowd_aggregate(usable, today)
        report.add_unmatched(unmatched, city["id"])
        report.add_unusable(unusable, city["id"])
        offers += usable
        statuses.append((label, "ок", f"получено {len(got)}, пригодно {len(usable)}, не опознано {len(unmatched)}, "
                                      f"непригодно {len(unusable)} ({origin})"))

    merged = [o.to_dict() for o in sorted(merge_by_priority(offers), key=lambda o: (o.store, o.ingredient or "", o.title))]
    # магазин, чей фид не загрузился, не теряет данные: берём его прежние реальные цены (демо не переносим)
    carried = [o for o in previous if o.get("store") in errored and o.get("source") != "demo"]
    data = {
        "city": city["id"], "name": city["name"], "demo": False, "currency": "RUB",
        "generated": today.isoformat(), "stores": city["stores"], "offers": merged + carried,
    }
    return data, statuses, len(errored)


def main(config_path=None, out_dir: Path = OUT_DIR, today: date | None = None, env=None, report_dir: Path = HERE,
         catalog_path: Path | None = None) -> int:
    today = today or date.today()
    env = os.environ if env is None else env
    config, path = load_config(config_path)
    catalog = Catalog.load(catalog_path) if catalog_path else Catalog.load()
    report = Report(catalog)
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"Конфиг: {path.name}" + ("  (адреса фидов только из переменных окружения)" if path == EXAMPLE_PATH else ""))

    errors, written = 0, []
    for city in config["cities"]:
        target = out_dir / f'{city["id"]}.json'
        data, statuses, errs = build_city(city, catalog, today, read_previous(target), env, report)
        errors += errs
        print(f'\n{city["name"]}:')
        for label, status, note in statuses:
            print(f"  {label:<20} {status:<9} {note}")
        if not data["offers"] and target.exists():
            print("  цен не получено: прежний файл города оставлен без изменений")
            continue
        target.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        written.append(city)
        print(f'  записано предложений: {len(data["offers"])}')

    if written:  # список городов обновляем, только если реально что-то записали
        cities = [{"id": c["id"], "name": c["name"], "stores": [s["id"] for s in c["stores"]]} for c in config["cities"]]
        (out_dir / "cities.json").write_text(json.dumps(cities, ensure_ascii=False, indent=1), encoding="utf-8")

    s = report.write(today, report_dir / "unmatched_items.json", report_dir / "unmatched_items.txt")
    print(f"\nНе опознано товаров: {s['unmatched_total']} (кандидатов в синонимы: {s['candidates']}), "
          f"непригодных: {s['unusable']}. Отчёт: pricing/unmatched_items.txt")
    return 1 if errors else 0


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Сборка файлов цен из фидов")
    ap.add_argument("config", nargs="?", help="конфиг источников (по умолчанию pricing/sources.json, затем sources.example.json)")
    ap.add_argument("--out", type=Path, default=OUT_DIR, help="куда писать файлы городов (по умолчанию docs/prices)")
    ap.add_argument("--catalog", type=Path, help="путь к catalog.json (по умолчанию docs/prices/catalog.json)")
    a = ap.parse_args()
    sys.exit(main(a.config, out_dir=a.out, catalog_path=a.catalog))
