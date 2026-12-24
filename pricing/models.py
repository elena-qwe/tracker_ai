from __future__ import annotations

from dataclasses import dataclass, asdict


@dataclass
class Offer:
    """Одно ценовое предложение: конкретный товар в конкретном магазине.

    ingredient — название из docs/prices/catalog.json (если None, приложение определит по title).
    pack       — {'value': 700, 'unit': 'g'|'kg'|'ml'|'l'|'pcs'} (если None, фасовка берётся из title).
    updated    — дата актуальности цены, ISO 'YYYY-MM-DD'.
    source     — откуда цена: 'feed', 'receipts', 'demo'.
    """
    store: str
    title: str
    price: float
    updated: str
    source: str
    ingredient: str | None = None
    pack: dict | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}
