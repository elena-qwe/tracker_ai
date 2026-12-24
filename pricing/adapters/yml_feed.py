from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Iterable

from ..models import Offer, clean_url
from .base import PriceSource, read_resource

# названия <param>, в которых магазины пишут фасовку
_PACK_PARAMS = {"вес", "масса", "объем", "объём", "фасовка", "вес нетто"}
_PARAM_UNITS = {"кг": "kg", "г": "g", "гр": "g", "л": "l", "мл": "ml", "шт": "pcs"}


class YmlFeedSource(PriceSource):
    """Товарный фид в формате YML (Яндекс.Маркет), который магазин отдаёт партнёрам.

    Читает <offer>: название (<name> или <model>), <price>, фасовку из <param>. Дату актуальности берёт из
    атрибута date у <yml_catalog>."""

    name = "feed"

    def __init__(self, store: str, location: str, headers: dict | None = None):
        self.store, self.location, self.headers = store, location, headers

    def fetch(self) -> Iterable[Offer]:
        root = ET.fromstring(read_resource(self.location, self.headers))
        updated = (root.get("date") or "")[:10]
        for el in root.iter("offer"):
            if el.get("available") == "false":
                continue
            title = (el.findtext("name") or el.findtext("model") or "").strip()
            price = el.findtext("price")
            if not title or not price:
                continue
            yield Offer(store=self.store, title=title, price=float(price.replace(",", ".")),
                        updated=updated, source=self.name, pack=self._pack(el),
                        url=clean_url(el.findtext("url")))  # у партнёрских фидов это партнёрская ссылка

    @staticmethod
    def _pack(el):
        for p in el.findall("param"):
            if (p.get("name") or "").strip().lower() in _PACK_PARAMS:
                unit = _PARAM_UNITS.get((p.get("unit") or "").strip().lower())
                m = re.match(r"\s*(\d+(?:[.,]\d+)?)", p.text or "")
                if unit and m:
                    return {"value": float(m.group(1).replace(",", ".")), "unit": unit}
        return None
