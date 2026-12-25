from __future__ import annotations

from dataclasses import dataclass, asdict
from urllib.parse import urlsplit


def clean_url(value) -> str | None:
    """Оставляет только обычную ссылку http(s): отсекает javascript:, data: и прочее, что нельзя показывать как ссылку."""
    if not value:
        return None
    url = str(value).strip()
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 2000:
        return None
    return url


def is_inline_json(location: str) -> bool:
    """Значение переменной окружения может быть не адресом, а самим JSON (так в CI передают данные, собранные вручную)."""
    return location.lstrip()[:1] in ("{", "[")


def redact(location: str) -> str:
    """Для логов и сообщений об ошибках: адрес фида часто содержит токен, поэтому показываем только хост."""
    if is_inline_json(location):
        return "<JSON из переменной>"
    if location.startswith(("http://", "https://")):
        return f"{urlsplit(location).scheme}://{urlsplit(location).hostname}/…"
    return location


@dataclass
class Offer:
    """Одно ценовое предложение: конкретный товар в конкретном магазине.

    ingredient — название из docs/prices/catalog.json (если None, приложение определит по title).
    pack       — {'value': 700, 'unit': 'g'|'kg'|'ml'|'l'|'pcs'} (если None, фасовка берётся из title).
    updated    — дата актуальности цены, ISO 'YYYY-MM-DD'.
    source     — откуда цена: 'feed', 'receipts', 'demo'.
    url        — ссылка на товар (в фиде партнёрской сети это партнёрская ссылка), только http(s).
    """
    store: str
    title: str
    price: float
    updated: str
    source: str
    ingredient: str | None = None
    pack: dict | None = None
    url: str | None = None

    def to_dict(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v is not None}
