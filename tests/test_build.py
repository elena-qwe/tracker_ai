import contextlib
import html
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

from pricing import build
from pricing.adapters.base import FeedError, read_resource
from pricing.adapters.yml_feed import YmlFeedSource
from pricing.adapters.json_feed import JsonFeedSource
from pricing.models import clean_url, redact
from pricing.normalize import normalize_offer

from tests.test_pricing import needs_catalog

SECRET_URL = "http://127.0.0.1:9/feed.xml?token=SECRET123"   # порт 9 закрыт: соединение сразу отклоняется
TODAY = date(2026, 12, 24)

YML = """<?xml version="1.0" encoding="UTF-8"?>
<yml_catalog date="2026-12-23T09:00:00+03:00"><shop><offers>
  <offer id="1"><name>Филе цыплёнка охлаждённое</name><price>499</price><url>https://cpa.example/click?aff=42&amp;p=1</url>
    <param name="Вес" unit="кг">1</param></offer>
  <offer id="2"><name>Молоко 3,2% 900 мл</name><price>94,5</price><url>javascript:alert(1)</url></offer>
  <offer id="3"><name>Шоколад горький 90 г</name><price>120</price></offer>
  <offer id="4"><name>Грудка цыплёнка-бройлера охл.</name><price>350</price></offer>
  <offer id="5"><name>Мука пшеничная в/с</name><price>70</price></offer>
</offers></shop></yml_catalog>"""


def config(stores=("pyaterochka", "spar")):
    return {"cities": [{
        "id": "moscow", "name": "Москва",
        "stores": [{"id": "pyaterochka", "name": "Пятёрочка"}, {"id": "spar", "name": "SPAR"}],
        "sources": [{"type": "yml", "store": s} for s in stores],
    }]}


class EnvAndSecretsTests(unittest.TestCase):
    def test_env_names(self):
        self.assertEqual(build.env_name("pyaterochka"), "FEED_PYATEROCHKA_URL")
        self.assertEqual(build.env_name("spar", "moscow"), "FEED_SPAR_MOSCOW_URL")
        self.assertEqual(build.env_name("my-store", "nizhny novgorod"), "FEED_MY_STORE_NIZHNY_NOVGOROD_URL")

    def test_location_priority_city_then_general_then_config(self):
        cfg = {"type": "yml", "store": "spar", "location": "from-config.xml"}
        env = {"FEED_SPAR_URL": "general", "FEED_SPAR_MOSCOW_URL": "city"}
        self.assertEqual(build.resolve_location(cfg, "moscow", env)[0], "city")
        self.assertEqual(build.resolve_location(cfg, "spb", env)[0], "general")
        self.assertEqual(build.resolve_location(cfg, "spb", {"FEED_SPAR_URL": "  "})[0], "from-config.xml")  # пустая переменная не в счёт
        self.assertEqual(build.resolve_location({"type": "yml", "store": "spar"}, "spb", {}), (None, None))

    def test_receipts_ignore_feed_env(self):
        cfg = {"type": "receipts", "store": "spar", "location": "data/receipts.json"}
        self.assertEqual(build.resolve_location(cfg, "moscow", {"FEED_SPAR_URL": "https://x"})[0], "data/receipts.json")

    def test_token_never_leaks_in_errors(self):
        with self.assertRaises(FeedError) as cm:
            read_resource(SECRET_URL, timeout=3)
        self.assertNotIn("SECRET123", str(cm.exception))
        self.assertNotIn("token", str(cm.exception))
        self.assertEqual(redact("https://partner.example/feeds/a.xml?token=SECRET123"), "https://partner.example/…")

    def test_clean_url_allows_only_http(self):
        self.assertEqual(clean_url(" https://a.b/c?x=1 "), "https://a.b/c?x=1")
        for bad in ("javascript:alert(1)", "data:text/html,x", "//a.b/c", "", None, "https://" + "a" * 2100):
            self.assertIsNone(clean_url(bad), bad)


@needs_catalog
class BuildTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self._tmp.name)
        self.feed = self.dir / "spar.xml"
        self.feed.write_text(YML, encoding="utf-8")
        self.cfg = self.dir / "cfg.json"
        self.cfg.write_text(json.dumps(config()), encoding="utf-8")
        self.out, self.rep = self.dir / "out", self.dir / "rep"
        self.rep.mkdir()

    def tearDown(self):
        self._tmp.cleanup()

    def run_build(self, env):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = build.main(self.cfg, out_dir=self.out, today=TODAY, env=env, report_dir=self.rep)
        return code, buf.getvalue()

    def test_feed_url_from_env_keeps_partner_link_and_missing_store(self):
        code, log = self.run_build({"FEED_SPAR_URL": str(self.feed)})
        self.assertEqual(code, 0)  # Пятёрочка не настроена: это «пропущен», а не ошибка
        self.assertIn("адрес фида не задан", log)
        data = json.loads((self.out / "moscow.json").read_text(encoding="utf-8"))
        self.assertFalse(data["demo"])
        self.assertEqual([s["id"] for s in data["stores"]], ["pyaterochka", "spar"])      # магазин остаётся в списке города...
        self.assertEqual({o["store"] for o in data["offers"]}, {"spar"})                    # ...но предложений у него нет
        by_ing = {o["ingredient"]: o for o in data["offers"]}
        self.assertEqual(by_ing["Куриное филе"]["url"], "https://cpa.example/click?aff=42&p=1")
        self.assertNotIn("url", by_ing["Молоко"])                                           # javascript: отброшен
        self.assertTrue((self.out / "cities.json").exists())

    def test_unmatched_report(self):
        self.run_build({"FEED_SPAR_URL": str(self.feed)})
        rep = json.loads((self.rep / "unmatched_items.json").read_text(encoding="utf-8"))
        candidates = {c["title"]: c["suggest"] for c in rep["candidates"]}
        self.assertIn("Куриное филе", candidates["Грудка цыплёнка-бройлера охл."])         # похоже на ингредиент: подсказка для синонима
        self.assertIn("Шоколад горький 90 г", rep["others_sample"])
        self.assertEqual([(u["title"], u["reason"]) for u in rep["unusable"]], [("Мука пшеничная в/с", "no_pack")])
        txt = (self.rep / "unmatched_items.txt").read_text(encoding="utf-8")
        self.assertIn("Грудка цыплёнка-бройлера охл.  →  Куриное филе", txt)
        self.assertIn("[нет фасовки в названии] Мука пшеничная в/с", txt)

    def test_failed_feed_keeps_previous_prices_and_hides_token(self):
        self.out.mkdir()
        (self.out / "moscow.json").write_text(json.dumps({"offers": [
            {"store": "spar", "title": "Молоко 900 мл", "price": 90, "updated": "2026-12-10", "source": "feed", "ingredient": "Молоко"},
            {"store": "spar", "title": "Рис 900 г", "price": 100, "updated": "2026-12-10", "source": "demo", "ingredient": "Рис"},
        ]}), encoding="utf-8")
        code, log = self.run_build({"FEED_SPAR_URL": SECRET_URL})
        self.assertEqual(code, 1)                                      # настоящая ошибка фида = ненулевой код
        self.assertNotIn("SECRET123", log)
        data = json.loads((self.out / "moscow.json").read_text(encoding="utf-8"))
        self.assertEqual([o["ingredient"] for o in data["offers"]], ["Молоко"])   # реальные цены сохранены, демо — нет
        self.assertEqual(data["offers"][0]["updated"], "2026-12-10")              # дата старая: приложение пометит ⏱

    def test_nothing_configured_leaves_existing_file_untouched(self):
        self.out.mkdir()
        target = self.out / "moscow.json"
        target.write_text('{"demo": true, "offers": [{"store": "spar"}]}', encoding="utf-8")
        code, log = self.run_build({})
        self.assertEqual(code, 0)
        self.assertEqual(target.read_text(encoding="utf-8"), '{"demo": true, "offers": [{"store": "spar"}]}')
        self.assertIn("оставлен без изменений", log)


class CustomCatalogTests(unittest.TestCase):
    """Каталог можно передать явно (так работает CI, где docs/prices нет): тесту не нужен локальный catalog.json."""

    def test_build_with_explicit_catalog_path(self):
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "catalog.json").write_text(json.dumps({"Молоко": {"basis": "l", "aliases": ["молоко"]}}), encoding="utf-8")
            (d / "f.xml").write_text(YML, encoding="utf-8")
            (d / "cfg.json").write_text(json.dumps(config()), encoding="utf-8")
            (d / "rep").mkdir()
            with contextlib.redirect_stdout(io.StringIO()):
                code = build.main(d / "cfg.json", out_dir=d / "out", today=TODAY, env={"FEED_SPAR_URL": str(d / "f.xml")},
                                  report_dir=d / "rep", catalog_path=d / "catalog.json")
            data = json.loads((d / "out" / "moscow.json").read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual([o["ingredient"] for o in data["offers"]], ["Молоко"])


class WorkflowTests(unittest.TestCase):
    """Правило проекта: сгенерированные цены не попадают в git. Workflow только публикует их в Pages."""
    TEXT = (Path(__file__).resolve().parent.parent / ".github" / "workflows" / "deploy.yml").read_text(encoding="utf-8")

    def test_publishes_via_pages_artifact(self):
        for needle in ("actions/upload-pages-artifact", "actions/deploy-pages", "actions/upload-artifact",
                       "workflow_dispatch", "schedule:", "unmatched_items.txt", "unmatched_items.json"):
            self.assertIn(needle, self.TEXT)

    def test_never_commits_or_pushes(self):
        for forbidden in ("git commit", "git push", "git add", "contents: write"):
            self.assertNotIn(forbidden, self.TEXT)

    def test_feed_urls_come_only_from_secrets(self):
        feed_lines = [l.strip() for l in self.TEXT.splitlines() if l.strip().startswith("FEED_")]
        self.assertTrue(feed_lines)
        for l in feed_lines:
            self.assertRegex(l, r"^FEED_[A-Z_]+_URL: \$\{\{ secrets\.FEED_[A-Z_]+_URL \}\}$")


ROOT = Path(__file__).resolve().parent.parent
PAYLOAD = (ROOT / "tests" / "fixtures" / "bookmarklet_payload.json").read_text(encoding="utf-8")


def manual_source_config():
    """Источник для данных закладки: берём из pricing/sources.example.json, чтобы тест ловил расхождение шаблона и формата файла."""
    cities = json.loads((ROOT / "pricing" / "sources.example.json").read_text(encoding="utf-8"))["cities"]
    return next(s for s in cities[0]["sources"] if s.get("env") == "pyaterochka_manual")


class BookmarkletDataTests(unittest.TestCase):
    def test_example_mapping_reads_bookmarklet_payload(self):
        cfg = manual_source_config()
        offers = {o.title: o for o in JsonFeedSource(cfg["store"], PAYLOAD, cfg["mapping"]).fetch()}   # JSON прямо строкой, как из секрета
        self.assertEqual(len(offers), 6)
        kuraga = offers["Курага"]
        self.assertEqual((kuraga.price, kuraga.pack, kuraga.updated), (120.0, {"value": 100.0, "unit": "g"}, "2026-12-25"))
        # «Цена за 100 г» = 120 ₽ за 100 г, то есть 1200 ₽/кг
        self.assertEqual(normalize_offer(kuraga.title, kuraga.price, kuraga.pack)["unit_price"], 1200.0)
        self.assertEqual(normalize_offer("Помело розовое", 300.0, offers["Помело розовое"].pack)["unit_price"], 300.0)
        self.assertEqual(normalize_offer("Авокадо", 300.0, offers["Авокадо Хасс 2шт."].pack), {"basis": "pcs", "unit_price": 150.0, "pack_value": 2.0, "pack_unit": "pcs"})
        self.assertIsNone(offers["Товар без фасовки в подписи"].pack)

    def test_inline_json_is_not_logged_or_treated_as_path(self):
        self.assertEqual(redact(PAYLOAD), "<JSON из переменной>")
        self.assertEqual(read_resource(PAYLOAD), PAYLOAD.encode("utf-8"))

    def test_env_name_for_manual_source(self):
        cfg = manual_source_config()
        env = {"FEED_PYATEROCHKA_MANUAL_SPB_URL": "[]", "FEED_PYATEROCHKA_SPB_URL": "https://yml.example/f.xml"}
        self.assertEqual(build.resolve_location(cfg, "spb", env), ("[]", "переменная FEED_PYATEROCHKA_MANUAL_SPB_URL"))
        self.assertEqual(build.resolve_location(cfg, "moscow", env), (None, None))   # переменная YML-фида на него не влияет

    def test_build_from_inline_json_secret(self):
        catalog = {"Курага": {"basis": "kg", "aliases": ["курага"]}, "Помело": {"basis": "kg", "aliases": ["помело"]}}
        config = {"cities": [{"id": "spb", "name": "СПб", "stores": [{"id": "pyaterochka", "name": "Пятёрочка"}],
                              "sources": [manual_source_config()]}]}
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            (d / "catalog.json").write_text(json.dumps(catalog), encoding="utf-8")
            (d / "cfg.json").write_text(json.dumps(config), encoding="utf-8")
            (d / "rep").mkdir()
            with contextlib.redirect_stdout(io.StringIO()):
                code = build.main(d / "cfg.json", out_dir=d / "out", today=TODAY, env={"FEED_PYATEROCHKA_MANUAL_SPB_URL": PAYLOAD},
                                  report_dir=d / "rep", catalog_path=d / "catalog.json")
            data = json.loads((d / "out" / "spb.json").read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(sorted(o["ingredient"] for o in data["offers"]), ["Курага", "Помело"])
        self.assertFalse(data["demo"])

    def test_install_page_is_in_sync_with_source(self):
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            import make_bookmarklet
        finally:
            sys.path.pop(0)
        url = make_bookmarklet.bookmarklet_url()
        self.assertTrue(url.startswith("javascript:"))
        self.assertIn(html.escape(url, quote=True), (ROOT / "tools" / "5ka_bookmarklet.html").read_text(encoding="utf-8"),
                      "tools/5ka_bookmarklet.html устарел: запустите python3 tools/make_bookmarklet.py")

    @unittest.skipUnless(shutil.which("node"), "нет node")
    def test_minified_bookmarklet_still_runs(self):
        sys.path.insert(0, str(ROOT / "tools"))
        try:
            import make_bookmarklet
        finally:
            sys.path.pop(0)
        code = make_bookmarklet.minify((ROOT / "tools" / "5ka_bookmarklet.js").read_text(encoding="utf-8"))
        self.assertNotIn("\n", code)
        script = "const vm=require('vm');const m={exports:{}};vm.runInNewContext(process.argv[1],{module:m});" \
                 "console.log(JSON.stringify(m.exports.parseCaption('Цена за 100 г')))"
        out = subprocess.run(["node", "-e", script, code], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(out, '{"value":100,"unit":"g"}')


class YmlUrlTests(unittest.TestCase):
    def test_url_is_read_from_feed(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "f.xml"
            p.write_text(YML, encoding="utf-8")
            offers = {o.title: o for o in YmlFeedSource("spar", str(p)).fetch()}
        self.assertEqual(offers["Филе цыплёнка охлаждённое"].url, "https://cpa.example/click?aff=42&p=1")
        self.assertIsNone(offers["Молоко 3,2% 900 мл"].url)


if __name__ == "__main__":
    unittest.main()
