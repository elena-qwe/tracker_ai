/* Букмарклет: собирает цены с УЖЕ ОТКРЫТОЙ вами страницы каталога 5ka.ru в JSON для pricing.build.

   Что он делает: читает карточки товаров, которые сейчас отрисованы на странице (название, цену, фасовку), и складывает
   их в localStorage сайта, пока вы листаете каталог сами. Потом вы скачиваете или копируете готовый JSON.
   Чего он НЕ делает: не отправляет сетевых запросов, не вызывает API сайта, не листает и не прокручивает страницы,
   не читает адрес доставки и данные аккаунта, работает только на 5ka.ru и только по вашему клику.
   Исходник написан без построчных комментариев и со знаками «;»: tools/make_bookmarklet.py превращает его в ссылку javascript:. */
(function (root) {
  'use strict';

  var KEY = 'tracker_ai_5ka_v1';
  var MAX_ITEMS = 600;
  var SECRET_LIMIT = 45000;
  var UNITS = { 'кг': 'kg', 'г': 'g', 'л': 'l', 'мл': 'ml', 'шт': 'pcs' };
  var CAPTION_RE = /^\s*(?:цена\s+за\s+)?(\d+(?:[.,]\d+)?)\s*(кг|г|мл|л|шт)\.?\s*$/i;

  /* «Цена за 100 г», «400 г», «1.8 кг», «2 шт» -> {value, unit}. Цена на карточке всегда относится к этому количеству. */
  function parseCaption(text) {
    var m = CAPTION_RE.exec(String(text || '').replace(/ /g, ' '));
    if (!m) { return null; }
    var value = parseFloat(m[1].replace(',', '.'));
    var unit = UNITS[m[2].toLowerCase()];
    return value > 0 && unit ? { value: value, unit: unit } : null;
  }

  function parsePrice(text) {
    var n = parseFloat(String(text == null ? '' : text).replace(',', '.'));
    return isFinite(n) && n > 0 ? Math.round(n * 100) / 100 : null;
  }

  /* Одна карточка -> {id, title, price, pack} или null, если это не товар в наличии с понятной ценой. */
  function readCard(card) {
    var id = (/^product-card-(\d+)$/.exec(card.getAttribute('data-qa') || '') || [])[1];
    var titleEl = card.querySelector('[data-qa="product-card-title"]');
    var title = titleEl ? titleEl.textContent.replace(/\s+/g, ' ').trim() : '';
    var avail = card.querySelector('link[itemprop="availability"]');
    if (!id || !title || (avail && !/InStock/i.test(avail.getAttribute('href') || ''))) { return null; }

    /* текущая цена: meta price вне блока «Старая цена» (priceSpecification) */
    var price = null;
    var offers = card.querySelector('[itemprop="offers"]');
    var metas = offers ? offers.querySelectorAll('meta[itemprop="price"]') : [];
    for (var i = 0; i < metas.length && price === null; i++) {
      if (!metas[i].closest('[itemprop="priceSpecification"]')) { price = parsePrice(metas[i].getAttribute('content')); }
    }
    if (price === null) { return null; }

    var pack = null;
    var caps = card.querySelectorAll('p[type="caption"]');
    for (var j = 0; j < caps.length && !pack; j++) {
      if (!caps[j].closest('[data-qa="rating-container"]')) { pack = parseCaption(caps[j].textContent); }
    }
    return { id: id, title: title, price: price, pack: pack };
  }

  function collect(doc) {
    var cards = doc.querySelectorAll('[itemprop="itemListElement"][itemtype$="schema.org/Product"]');
    var items = [];
    for (var i = 0; i < cards.length; i++) {
      var it = readCard(cards[i]);
      if (it) { items.push(it); }
    }
    return { found: cards.length, items: items };
  }

  function isoDate(d) {
    function p(n) { return (n < 10 ? '0' : '') + n; }
    return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate());
  }

  /* Формат, который понимает JsonFeedSource (mapping в pricing/sources.example.json). */
  function buildPayload(items, today) {
    return {
      source: '5ka-bookmarklet',
      store: 'pyaterochka',
      collected: today,
      offers: items.map(function (it) {
        var o = { id: it.id, title: it.title, price: it.price, updated: it.updated || today };
        if (it.pack) { o.pack_value = it.pack.value; o.pack_unit = it.pack.unit; }
        return o;
      })
    };
  }

  /* Map хранит порядок добавления (у объекта с числовыми ключами он терялся): при переполнении отбрасываются самые давние. */
  function merge(stored, fresh, today) {
    var byId = new Map();
    stored.forEach(function (it) { byId.set(it.id, it); });
    fresh.forEach(function (it) { it.updated = today; byId.delete(it.id); byId.set(it.id, it); });
    return Array.from(byId.values()).slice(-MAX_ITEMS);
  }

  if (typeof window === 'undefined') {
    module.exports = { parseCaption: parseCaption, parsePrice: parsePrice, buildPayload: buildPayload, merge: merge, isoDate: isoDate };
    return;
  }

  function load() {
    try { return JSON.parse(root.localStorage.getItem(KEY) || '[]'); } catch (e) { return []; }
  }
  function save(items) {
    try { root.localStorage.setItem(KEY, JSON.stringify(items)); } catch (e) { return false; }
    return true;
  }

  function el(tag, css, text) {
    var e = root.document.createElement(tag);
    if (css) { e.style.cssText = css; }
    if (text) { e.textContent = text; }
    return e;
  }

  function run() {
    var doc = root.document;
    var old = doc.getElementById('tracker-ai-5ka-panel');
    if (old) { old.remove(); }

    var panel = el('div', 'position:fixed;right:16px;bottom:16px;width:310px;max-width:calc(100vw - 32px);z-index:2147483647;' +
      'background:#fff;color:#111;border:1px solid #ddd;border-radius:14px;box-shadow:0 8px 30px rgba(0,0,0,.25);' +
      'font:14px/1.4 system-ui,sans-serif;padding:14px;');
    panel.id = 'tracker-ai-5ka-panel';
    var msg = el('div', 'margin:6px 0 10px;');
    var status = el('div', 'margin-top:8px;font-size:12px;color:#555;');
    var row = el('div', 'display:flex;gap:6px;flex-wrap:wrap;');
    var head = el('div', 'display:flex;justify-content:space-between;align-items:center;');
    head.appendChild(el('b', '', 'Цены 5ka.ru → JSON'));
    var close = el('button', 'border:0;background:none;font-size:18px;cursor:pointer;color:#666;', '×');
    close.onclick = function () { panel.remove(); };
    head.appendChild(close);

    var today = isoDate(new Date());
    var host = root.location.hostname;
    var onSite = host === '5ka.ru' || /\.5ka\.ru$/.test(host);
    var stored = load();

    function json() { return JSON.stringify(buildPayload(stored, today)); }
    function size() { return new root.Blob([json()]).size; }
    function btn(label, fn, primary) {
      var b = el('button', 'border:0;border-radius:10px;padding:8px 10px;cursor:pointer;font:inherit;' +
        (primary ? 'background:#2b8a57;color:#fff;' : 'background:#eee;color:#111;'), label);
      b.onclick = fn;
      row.appendChild(b);
    }
    function summary(found, added) {
      var kb = Math.round(size() / 100) / 10;
      var t = 'На странице карточек: ' + found + (added === null ? '' : ', добавлено: ' + added) + '. В наборе: ' + stored.length + ' (' + kb + ' КБ).';
      if (size() > SECRET_LIMIT) { t += ' Больше лимита секрета GitHub (48 КБ): скачайте набор и очистите.'; }
      msg.textContent = t;
    }

    panel.appendChild(head);
    panel.appendChild(msg);
    panel.appendChild(row);
    panel.appendChild(status);
    doc.body.appendChild(panel);

    if (!onSite) {
      msg.textContent = 'Работает только на 5ka.ru: откройте страницу каталога Пятёрочки и нажмите закладку снова.';
      return;
    }
    var res = collect(doc);
    var before = stored.length;
    stored = merge(stored, res.items, today);
    if (!save(stored)) { status.textContent = 'Браузер не дал сохранить набор: данные только в этом окне.'; }
    summary(res.found, stored.length - before);
    if (!res.found) { msg.textContent = 'Карточки товаров не найдены. Откройте страницу категории (например, «Овощи, фрукты, орехи») и нажмите закладку снова. ' + msg.textContent; }

    btn('Скачать JSON', function () {
      var url = root.URL.createObjectURL(new root.Blob([json()], { type: 'application/json' }));
      var a = el('a');
      a.href = url;
      a.download = '5ka_prices_' + today + '.json';
      doc.body.appendChild(a);
      a.click();
      a.remove();
      root.setTimeout(function () { root.URL.revokeObjectURL(url); }, 1000);
      status.textContent = 'Файл ' + a.download + ' скачан.';
    }, true);
    btn('Копировать', function () {
      function ok() { status.textContent = 'JSON скопирован в буфер обмена.'; }
      function fallback() {
        var ta = el('textarea', 'position:fixed;left:-9999px;');
        ta.value = json();
        doc.body.appendChild(ta);
        ta.select();
        var done = false;
        try { done = doc.execCommand('copy'); } catch (e) { done = false; }
        ta.remove();
        if (done) { ok(); } else { status.textContent = 'Не удалось скопировать: используйте «Скачать JSON».'; }
      }
      if (root.navigator.clipboard && root.navigator.clipboard.writeText) { root.navigator.clipboard.writeText(json()).then(ok, fallback); } else { fallback(); }
    });
    btn('Очистить набор', function () {
      stored = [];
      save(stored);
      summary(res.found, null);
      status.textContent = 'Набор очищен.';
    });
  }

  run();
})(typeof window !== 'undefined' ? window : this);
