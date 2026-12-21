# Tracker AI — Telegram Mini App

- `webapp/` — сам мини-апп (статика: один `index.html`), его нужно выложить на HTTPS-хостинг
- `bot.py` — бот на aiogram 3, открывает мини-апп кнопкой и кнопкой меню

## 1. Выложить мини-апп на бесплатный HTTPS

Telegram открывает мини-аппы только по `https://`. Все варианты ниже бесплатны и дают HTTPS сразу.

### Вариант A — Cloudflare Pages (без Git, самый быстрый)
1. Зарегистрироваться на https://dash.cloudflare.com → **Workers & Pages** → **Create** → **Pages** → **Upload assets**.
2. Загрузить папку `webapp/`, нажать **Deploy**.
3. Получить адрес вида `https://<имя>.pages.dev`.

### Вариант B — GitHub Pages
1. Создать публичный репозиторий, залить в него содержимое `webapp/` (файл `index.html` в корне).
2. **Settings → Pages → Deploy from a branch → main / root**.
3. Адрес: `https://<логин>.github.io/<репозиторий>/`.

### Вариант C — Netlify
1. https://app.netlify.com/drop — перетащить папку `webapp/` в окно.
2. Адрес: `https://<случайное-имя>.netlify.app` (имя можно сменить в настройках).

(Ещё подойдут Vercel и Surge.sh — принцип тот же.)

## 2. Создать бота
1. В Telegram открыть [@BotFather](https://t.me/BotFather) → `/newbot` → получить токен.
2. (Необязательно) `/newapp` — зарегистрировать мини-апп с прямой ссылкой `t.me/<бот>/<апп>`.

## 3. Запустить бота

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python bot.py
```

Токен и адрес мини-аппа берутся из файла `.env` (он в `.gitignore`, в репозиторий не попадёт):

```
BOT_TOKEN=токен_от_BotFather
WEBAPP_URL=https://<ваш-адрес-из-шага-1>
```

Написать боту `/start` → появится кнопка «Открыть трекер». Также будет кнопка «Трекер» в меню рядом с полем ввода.

> Бот работает через long polling, поэтому ему **не нужен** HTTPS и белый IP — он может работать прямо на вашем компьютере.
> Чтобы бот работал постоянно, его нужно запустить на сервере (например, бесплатные тарифы Oracle Cloud / Fly.io / PythonAnywhere и т. п.).

## Обновление мини-аппа
Просто заново загрузите изменённый `index.html` на хостинг. Если Telegram показывает старую версию — добавьте к URL версию: `WEBAPP_URL=https://.../?v=2`.

## Отладка
`webapp/index.html` можно открыть и в обычном браузере — без Telegram он покажет «друг» вместо имени, остальное работает.
