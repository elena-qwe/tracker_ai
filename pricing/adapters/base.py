from __future__ import annotations

import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Iterable

from ..models import Offer, redact


class PriceSource(ABC):
    """Источник цен. Любой источник отдаёт Offer'ы, а дальше всё одинаково:
    сопоставление с каталогом, нормализация, слияние, запись в docs/prices/<город>.json.

    Допустимые источники: официальные партнёрские фиды, открытые данные об акциях и цены из чеков,
    которые пользователи сами добавили. Парсинг сайтов с обходом защиты от ботов не поддерживается."""

    name = "source"

    @abstractmethod
    def fetch(self) -> Iterable[Offer]:
        ...


class FeedError(RuntimeError):
    """Фид не удалось получить. В тексте нет адреса целиком: в нём может быть токен партнёра."""


def read_resource(location: str, headers: dict | None = None, timeout: int = 60) -> bytes:
    """Читает локальный файл или https-адрес фида (с заголовками авторизации партнёра, если нужны)."""
    if location.startswith(("http://", "https://")):
        req = urllib.request.Request(location, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 — адрес задаёт владелец проекта
                return resp.read()
        except urllib.error.HTTPError as e:
            raise FeedError(f"{redact(location)}: HTTP {e.code}") from None  # from None: не тянем исходное сообщение с адресом
        except Exception as e:  # noqa: BLE001
            raise FeedError(f"{redact(location)}: {type(e).__name__}") from None
    return Path(location).read_bytes()
