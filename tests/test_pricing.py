import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pricing.adapters.json_feed import JsonFeedSource
from pricing.adapters.receipts import Receipt, ReceiptItem, ReceiptPriceSource, parse_fiscal_qr
from pricing.adapters.yml_feed import YmlFeedSource
from pricing.aggregate import attach_ingredients, crowd_aggregate, merge_by_priority
from pricing.catalog import Catalog
from pricing.models import Offer
from pricing.normalize import normalize_offer

ROOT = Path(__file__).resolve().parent.parent
# docs/prices/ не хранится в git (см. .gitignore): на чистом клоне каталога нет, тесты, которым он нужен, пропускаются.
# Восстановить: положите catalog.json в docs/prices/ и выполните  python3 -m pricing.make_demo
CATALOG_PATH = ROOT / "docs" / "prices" / "catalog.json"
CATALOG = Catalog.load() if CATALOG_PATH.exists() else None
needs_catalog = unittest.skipIf(CATALOG is None, "нет docs/prices/catalog.json (папка не хранится в git)")


class NormalizeTests(unittest.TestCase):
    def test_shared_cases(self):
        for c in json.loads((ROOT / "tests" / "normalize_cases.json").read_text(encoding="utf-8")):
            with self.subTest(c["title"]):
                n = normalize_offer(c["title"], c["price"], c.get("pack"))
                if c["basis"] is None:
                    self.assertIsNone(n)
                else:
                    self.assertEqual(n["basis"], c["basis"])
                    self.assertAlmostEqual(n["unit_price"], c["unit_price"], places=2)

    def test_chicken_example_from_spec(self):
        a = normalize_offer("Куриное филе 700 г", 329)
        b = normalize_offer("Филе цыплёнка 1 кг", 499)
        self.assertLess(a["unit_price"], b["unit_price"])  # 470 ₽/кг против 499 ₽/кг

    @needs_catalog
    def test_chicken_example_matches_one_product(self):
        self.assertEqual(CATALOG.match("Куриное филе 700 г"), CATALOG.match("Филе цыплёнка 1 кг"))


@needs_catalog
class CatalogTests(unittest.TestCase):
    def test_longest_alias_wins(self):
        self.assertEqual(CATALOG.match("Паста томатная 270 г"), "Томатная паста")
        self.assertEqual(CATALOG.match("Фузилли 450 г"), "Паста")
        self.assertEqual(CATALOG.match("Томаты в собственном соку 400 г"), "Томаты в собственном соку")
        self.assertEqual(CATALOG.match("Томаты 500 г"), "Помидоры")
        self.assertIsNone(CATALOG.match("Шоколад горький 90 г"))

    def test_demo_data_is_consistent(self):
        files = [p for p in (ROOT / "docs" / "prices").glob("*.json") if p.name not in ("catalog.json", "cities.json")]
        self.assertTrue(files)
        for f in files:
            data = json.loads(f.read_text(encoding="utf-8"))
            self.assertTrue(data["demo"], f"{f.name}: демо-файл должен быть помечен demo: true")
            for o in data["offers"]:
                n = normalize_offer(o["title"], o["price"], o.get("pack"))
                self.assertIsNotNone(n, o)
                self.assertEqual(n["basis"], CATALOG.items[CATALOG.match(o["title"])]["basis"], o)


YML = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog date="2026-12-20T10:00:00+03:00"><shop><offers>
  <offer id="1"><name>Филе цыплёнка охлаждённое</name><price>499</price><param name="Вес" unit="кг">1</param></offer>
  <offer id="2" available="false"><name>Молоко 3,2% 900 мл</name><price>90</price></offer>
  <offer id="3"><name>Молоко 3,2% 900 мл</name><price>94,5</price></offer>
</offers></shop></yml_catalog>"""


class AdapterTests(unittest.TestCase):
    def test_yml_feed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "feed.xml"
            p.write_text(YML, encoding="utf-8")
            offers = list(YmlFeedSource("spar", str(p)).fetch())
        self.assertEqual([o.title for o in offers], ["Филе цыплёнка охлаждённое", "Молоко 3,2% 900 мл"])  # недоступный товар пропущен
        self.assertEqual(offers[0].pack, {"value": 1.0, "unit": "kg"})
        self.assertEqual(offers[0].updated, "2026-12-20")
        self.assertEqual(offers[1].price, 94.5)

    def test_json_feed_mapping(self):
        feed = {"data": {"products": [{"name": "Сметана 20% 300 г", "price": {"current": 75}, "updated_at": "2026-12-21T08:00:00"}]}}
        mapping = {"items": "data.products", "title": "name", "price": "price.current", "updated": "updated_at"}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "feed.json"
            p.write_text(json.dumps(feed, ensure_ascii=False), encoding="utf-8")
            offers = list(JsonFeedSource("pyaterochka", str(p), mapping).fetch())
        self.assertEqual((offers[0].price, offers[0].updated), (75.0, "2026-12-21"))

    def test_fiscal_qr(self):
        qr = parse_fiscal_qr("t=20261105T1830&s=1349.97&fn=9287440300000000&i=12345&fp=1234567890&n=1")
        self.assertEqual((qr["date"], qr["sum"], qr["fp"]), ("2026-11-05", 1349.97, "1234567890"))
        with self.assertRaises(ValueError):
            parse_fiscal_qr("t=20261105T1830&s=10")

    def test_receipts_to_offers(self):
        r = Receipt("spar", "2026-12-20", [
            ReceiptItem("ФИЛЕ ЦЫПЛЕНКА ОХЛ", total=252.5, quantity=0.5, weighed=True),   # 505 ₽/кг
            ReceiptItem("Молоко 3,2% 900 мл", total=190, quantity=2),                      # 95 ₽ за штуку
            ReceiptItem("Брак", total=0, quantity=1),
        ])
        o1, o2 = list(ReceiptPriceSource([r]).fetch())
        self.assertEqual((o1.price, o1.pack), (505.0, {"value": 1, "unit": "kg"}))
        self.assertEqual(o2.price, 95.0)

    @needs_catalog
    def test_crowd_aggregate_drops_outliers_and_needs_two_observations(self):
        today = date(2026, 12, 24)
        mk = lambda price, d: Offer("spar", "Филе цыплёнка", price, d, "receipts", pack={"value": 1, "unit": "kg"})
        offers, _ = attach_ingredients([mk(500, "2026-12-20"), mk(520, "2026-12-22"), mk(50, "2026-12-23"),   # 50 — опечатка
                                        mk(900, "2026-10-01")], CATALOG)                                     # старое наблюдение
        out = crowd_aggregate(offers, today)
        self.assertEqual(len(out), 1)
        self.assertEqual((out[0].price, out[0].updated, out[0].ingredient), (510.0, "2026-12-22", "Куриное филе"))
        self.assertEqual(crowd_aggregate(offers[:1], today), [])  # одного наблюдения мало

    def test_merge_prefers_feed_over_receipts(self):
        feed = Offer("spar", "x", 1, "2026-12-20", "feed", ingredient="Молоко")
        rec = Offer("spar", "x", 2, "2026-12-21", "receipts", ingredient="Молоко")
        other = Offer("spar", "y", 3, "2026-12-21", "receipts", ingredient="Рис")
        self.assertEqual(merge_by_priority([rec, feed, other]), [feed, other])


if __name__ == "__main__":
    unittest.main()
