"""Краудсорсинг: цены из кассовых чеков, которые пользователи добавили сами.

Как это работает:
1. Пользователь сканирует QR-код на чеке (в мини-аппе это tg.showScanQrPopup) или присылает фото.
2. parse_fiscal_qr() разбирает строку QR (дата, сумма, ФН/ФД/ФП) — позиций в самом QR нет.
3. ReceiptProvider по этим реквизитам получает позиции чека. Реализация зависит от доступа: официальное API ФНС
   (регистрация и согласие пользователя) или лицензированный оператор. Здесь только интерфейс, без обхода чьей-либо защиты.
4. ReceiptPriceSource превращает позиции в Offer'ы с ценой за единицу. Дальше их агрегирует aggregate.crowd_aggregate.

Личные данные пользователя в базу цен не попадают: сохраняются только магазин, товар, цена и дата."""
from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable
from urllib.parse import parse_qsl

from ..models import Offer
from .base import PriceSource


@dataclass
class ReceiptItem:
    name: str
    total: float            # сумма по позиции, ₽
    quantity: float         # количество: штуки или килограммы для весового товара
    weighed: bool = False   # True, если quantity — это кг


@dataclass
class Receipt:
    store: str              # id магазина в нашей базе (определяется по ИНН продавца)
    date: str               # ISO 'YYYY-MM-DD'
    items: list[ReceiptItem] = field(default_factory=list)


def parse_fiscal_qr(text: str) -> dict:
    """Разбирает строку QR чека: 't=20260105T1830&s=1349.97&fn=9287440300000000&i=12345&fp=1234567890&n=1'."""
    raw = dict(parse_qsl(text.strip(), keep_blank_values=True))
    missing = [k for k in ("t", "s", "fn", "i", "fp") if k not in raw]
    if missing:
        raise ValueError(f"В QR-коде чека нет полей: {', '.join(missing)}")
    t = raw["t"]  # 20260105T1830 или 20260105T183015
    return {
        "date": f"{t[0:4]}-{t[4:6]}-{t[6:8]}",
        "sum": float(raw["s"].replace(",", ".")),
        "fn": raw["fn"], "i": raw["i"], "fp": raw["fp"], "n": raw.get("n", "1"),
    }


class ReceiptProvider(ABC):
    """Получает позиции чека по реквизитам из QR. Реализуется отдельно под доступный легальный канал."""

    @abstractmethod
    def fetch_receipt(self, qr: dict) -> Receipt:
        ...


class ReceiptPriceSource(PriceSource):
    name = "receipts"

    def __init__(self, receipts: Iterable[Receipt]):
        self.receipts = list(receipts)

    @classmethod
    def from_file(cls, path: str | Path) -> "ReceiptPriceSource":
        """Читает накопленные чеки: [{store, date, items:[{name, total, quantity, weighed}]}]."""
        rows = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(Receipt(r["store"], r["date"], [ReceiptItem(**i) for i in r["items"]]) for r in rows)

    def fetch(self) -> Iterable[Offer]:
        for r in self.receipts:
            for it in r.items:
                if it.quantity <= 0 or it.total <= 0:
                    continue
                unit_price = round(it.total / it.quantity, 2)
                # весовой товар: цена за 1 кг; штучный: цена за штуку, фасовка берётся из названия
                yield Offer(store=r.store, title=it.name, price=unit_price, updated=r.date, source=self.name,
                            pack={"value": 1, "unit": "kg"} if it.weighed else None)
