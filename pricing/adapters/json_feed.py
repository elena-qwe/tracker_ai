from __future__ import annotations

import json
from typing import Iterable

from ..models import Offer, clean_url
from .base import PriceSource, read_resource


def _dig(obj, path: str):
    for part in path.split("."):
        if obj is None:
            return None
        obj = obj.get(part) if isinstance(obj, dict) else None
    return obj


class JsonFeedSource(PriceSource):
    """Универсальный JSON-фид (партнёрское API магазина или открытые данные об акциях).

    mapping связывает поля фида с полями Offer, например:
    {"items": "data.products", "title": "name", "price": "price.current", "updated": "updated_at",
     "pack_value": "weight", "pack_unit": "unit", "url": "link"}   (url и pack_* необязательны)"""

    name = "feed"

    def __init__(self, store: str, location: str, mapping: dict, headers: dict | None = None):
        self.store, self.location, self.mapping, self.headers = store, location, mapping, headers

    def fetch(self) -> Iterable[Offer]:
        m = self.mapping
        data = json.loads(read_resource(self.location, self.headers))
        for row in (_dig(data, m["items"]) if m.get("items") else data) or []:
            title, price = _dig(row, m["title"]), _dig(row, m["price"])
            if not title or price is None:
                continue
            pv, pu = _dig(row, m.get("pack_value", "")), _dig(row, m.get("pack_unit", ""))
            yield Offer(
                store=self.store, title=str(title), price=float(price),
                updated=str(_dig(row, m.get("updated", "")) or "")[:10], source=self.name,
                pack={"value": float(pv), "unit": str(pu).lower()} if pv and pu else None,
                url=clean_url(_dig(row, m.get("url", ""))),
            )
