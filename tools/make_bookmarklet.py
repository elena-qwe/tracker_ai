"""Собирает ссылку-закладку (javascript:) из tools/5ka_bookmarklet.js и страницу установки tools/5ka_bookmarklet.html.

Запуск:  python3 tools/make_bookmarklet.py
Страницу откройте у себя в браузере (двойной клик по файлу) и перетащите ссылку на панель закладок."""
from __future__ import annotations

import html
import re
from pathlib import Path
from urllib.parse import quote

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "5ka_bookmarklet.js"
PAGE = HERE / "5ka_bookmarklet.html"


def minify(src: str) -> str:
    """Убирает блочные комментарии и отступы. Исходник без построчных комментариев и со знаками «;», поэтому строки можно склеить."""
    src = re.sub(r"/\*.*?\*/", "", src, flags=re.S)
    return " ".join(line.strip() for line in src.splitlines() if line.strip())


def bookmarklet_url(src: str | None = None) -> str:
    code = minify(SOURCE.read_text(encoding="utf-8") if src is None else src)
    return "javascript:" + quote(code, safe="")


PAGE_TEMPLATE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><title>Закладка: цены с 5ka.ru</title>
<style>body{font:16px/1.5 system-ui,sans-serif;max-width:640px;margin:40px auto;padding:0 16px;color:#111}
a.bm{display:inline-block;background:#2b8a57;color:#fff;padding:10px 16px;border-radius:10px;text-decoration:none;font-weight:600}
textarea{width:100%;height:90px;font:12px monospace}</style></head><body>
<h1>Закладка «Цены 5ka.ru»</h1>
<p><b>Установка:</b> перетащите кнопку на панель закладок браузера (если панели нет, включите её: Ctrl+Shift+B).</p>
<p><a class="bm" href="{href}">Цены 5ka.ru → JSON</a></p>
<p>Если перетащить не получается, создайте закладку вручную и вставьте в поле «URL» текст из поля ниже.</p>
<textarea readonly onclick="this.select()">{raw}</textarea>
<h2>Как пользоваться</h2>
<ol>
<li>Откройте на 5ka.ru страницу каталога (например, «Овощи, фрукты, орехи») и убедитесь, что выбран нужный адрес доставки: цены зависят от магазина.</li>
<li>Нажмите закладку: справа внизу появится панель, карточки с этой страницы попадут в набор.</li>
<li>Перейдите на следующую страницу или категорию сами и нажмите закладку снова: набор копится.</li>
<li>Нажмите «Скачать JSON» или «Копировать». Дальше: раздел «Ручной сбор с сайта Пятёрочки» в README.md проекта.</li>
</ol>
<p>Закладка читает только то, что уже показано на странице. Она не делает запросов, не листает страницы и не трогает адрес и аккаунт.
Условия сайта 5ka.ru о сборе данных проверьте сами.</p>
</body></html>
"""


def main() -> None:
    href = bookmarklet_url()
    PAGE.write_text(PAGE_TEMPLATE.replace("{href}", html.escape(href, quote=True)).replace("{raw}", html.escape(href)), encoding="utf-8")
    print(f"{PAGE.name}: ссылка {len(href)} символов")


if __name__ == "__main__":
    main()
