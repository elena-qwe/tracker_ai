// Модуль цен: нормализация товаров к единой мере и сравнение корзины по магазинам.
// Логика нормализации дублирует pricing/normalize.py; общие тест-кейсы: tests/normalize_cases.json.
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.Prices = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const norm = s => String(s).toLowerCase().replace(/ё/g, 'е');
  const escapeRe = s => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const num = s => parseFloat(String(s).replace(',', '.'));

  // ───────── 1. Нормализация: цена за 1 кг / 1 л / 1 шт ─────────
  // единица в тексте → [базовая единица, множитель]
  const UNITS = { 'кг': ['g', 1000], 'грамм': ['g', 1], 'гр': ['g', 1], 'г': ['g', 1],
                  'литр': ['ml', 1000], 'л': ['ml', 1000], 'мл': ['ml', 1], 'шт': ['pcs', 1] };
  const UNIT_RE = '(кг|грамм|гр|г|мл|литр|л|шт)';
  const NUM = '(\\d+(?:[.,]\\d+)?)';
  const NOT_ALNUM = '(^|[^a-zа-я0-9])'; // «С1 10 шт»: единица не должна прилипать к буквам
  // «6 x 125 г», «2*500г»: x — латинская, русская «х», «×» или «*»
  const MULTI = new RegExp(NOT_ALNUM + '(\\d+)\\s*[xх×*]\\s*' + NUM + '\\s*' + UNIT_RE + '(?![a-zа-я])');
  const SINGLE = new RegExp(NOT_ALNUM + NUM + '\\s*' + UNIT_RE + '(?![a-zа-я])');
  const PACK_UNITS = { g: ['g', 1], kg: ['g', 1000], ml: ['ml', 1], l: ['ml', 1000], pcs: ['pcs', 1] };
  const BASIS = { g: 'kg', ml: 'l', pcs: 'pcs' };

  // Достаёт фасовку из названия: {value, unit: 'g'|'ml'|'pcs'} или null
  function parsePack(title) {
    const t = norm(title);
    let m = MULTI.exec(t);
    if (m) { const [base, mult] = UNITS[m[4]]; return { value: parseInt(m[2], 10) * num(m[3]) * mult, unit: base }; }
    m = SINGLE.exec(t);
    if (m) { const [base, mult] = UNITS[m[3]]; return { value: num(m[2]) * mult, unit: base }; }
    return null;
  }

  // Приводит предложение к цене за базовую единицу.
  // offer: {title, price, pack?: {value, unit: g|kg|ml|l|pcs}}.
  // Возвращает {basis: 'kg'|'l'|'pcs', unitPrice, packValue, packUnit} или null, если фасовку определить нельзя.
  function normalizeOffer(offer) {
    let base, value;
    const p = offer.pack;
    if (p && PACK_UNITS[p.unit] && p.value) {
      base = PACK_UNITS[p.unit][0];
      value = p.value * PACK_UNITS[p.unit][1];
    } else {
      const parsed = parsePack(offer.title);
      if (!parsed) return null;
      value = parsed.value; base = parsed.unit;
    }
    if (!(value > 0) || !(offer.price > 0)) return null;
    const per = base === 'pcs' ? 1 : 1000; // граммы и миллилитры → за 1 кг / 1 л
    return { basis: BASIS[base], unitPrice: Math.round(offer.price / value * per * 100) / 100, packValue: value, packUnit: base };
  }

  // ───────── 2. Сопоставление названия товара с ингредиентом ─────────
  function makeMatcher(catalog) {
    const rules = [];
    for (const [name, spec] of Object.entries(catalog)) {
      if (name.startsWith('_')) continue;
      for (const alias of [...(spec.aliases || []), name]) {
        const a = norm(alias);
        rules.push({ len: a.length, rx: new RegExp(NOT_ALNUM + escapeRe(a)), name });
      }
    }
    rules.sort((x, y) => y.len - x.len); // длинный алиас важнее («томатная паста» против «паста»)
    return title => { const t = norm(title); const r = rules.find(r => r.rx.test(t)); return r ? r.name : null; };
  }

  // Ссылка годится, только если это обычный http(s): из фида приходит чужой текст, javascript: и подобное отсекаем.
  const safeUrl = u => (typeof u === 'string' && /^https?:\/\/[^\s]+$/i.test(u) && u.length <= 2000) ? u : null;

  // Магазины, у которых в файле города есть хотя бы одно предложение. Остальным интерфейс покажет «Нет данных для этого города».
  const storesWithData = offers => new Set(offers.map(o => o.store));

  // Готовит предложения из файла города: определяет ингредиент и считает цену за единицу.
  // Предложения, которые не удалось опознать или нормализовать, пропускаются и считаются в dropped.
  function prepare(data, catalog) {
    const match = makeMatcher(catalog);
    const offers = [];
    let dropped = 0;
    for (const o of data.offers || []) {
      const ingredient = o.ingredient || match(o.title);
      const n = normalizeOffer(o);
      const spec = ingredient && catalog[ingredient];
      if (!spec || !n || n.basis !== spec.basis) { dropped++; continue; }
      offers.push({ store: o.store, title: o.title, price: o.price, updated: o.updated || null, source: o.source || null,
                    url: safeUrl(o.url), ingredient, basis: n.basis, unitPrice: n.unitPrice });
    }
    return { offers, dropped };
  }

  // ───────── 3. Сколько нужно купить (в базовых единицах ингредиента) ─────────
  // qty и unit — из списка покупок («600 г», «2 шт», «8 ломт.»). null, если перевести нельзя.
  function need(name, qty, unit, catalog) {
    const spec = catalog[name];
    if (!spec) return null;
    if (unit === 'г' && spec.basis === 'kg') return { basis: 'kg', amount: qty / 1000 };
    if (unit === 'мл' && spec.basis === 'l') return { basis: 'l', amount: qty / 1000 };
    if (unit === 'шт' && spec.basis === 'pcs') return { basis: 'pcs', amount: qty };
    const grams = spec.perUnit && spec.perUnit[unit];
    if (grams && spec.basis === 'kg') return { basis: 'kg', amount: qty * grams / 1000 };
    return null;
  }

  // ───────── 4. Сравнение корзины ─────────
  const DAY = 86400000;
  const isStale = (updated, today, days) => !updated || (today - new Date(updated)) / DAY > days;

  // items: [{key, name, qty, unit}] — позиции списка покупок. offers — результат prepare().offers.
  // Для каждого магазина берётся самое выгодное предложение по цене за единицу.
  function compareBasket(items, offers, storeIds, catalog, opts = {}) {
    const today = opts.today || new Date();
    const staleDays = opts.staleDays || 14;
    const best = new Map();
    for (const o of offers) {
      if (!storeIds.includes(o.store)) continue;
      const k = o.store + '|' + o.ingredient;
      const cur = best.get(k);
      if (!cur || o.unitPrice < cur.unitPrice) best.set(k, o);
    }

    const rows = items.map(it => {
      const nd = need(it.name, it.qty, it.unit, catalog);
      const cells = {};
      let cheapest = null;
      for (const s of storeIds) {
        const o = nd && best.get(s + '|' + it.name);
        if (!o || o.basis !== nd.basis) continue;
        const cell = { cost: nd.amount * o.unitPrice, unitPrice: o.unitPrice, basis: o.basis, title: o.title, url: o.url || null,
                       updated: o.updated, stale: isStale(o.updated, today, staleDays) };
        cells[s] = cell;
        if (!cheapest || cell.cost < cells[cheapest].cost) cheapest = s;
      }
      return { key: it.key, name: it.name, need: nd, cells, cheapest };
    });

    const stores = storeIds.map(id => {
      const priced = rows.filter(r => r.cells[id]);
      const dates = priced.map(r => r.cells[id].updated).filter(Boolean).sort();
      return {
        id,
        total: priced.reduce((sum, r) => sum + r.cells[id].cost, 0),
        covered: priced.length,
        missing: rows.filter(r => !r.cells[id]).map(r => r.name),
        oldest: dates[0] || null,
        newest: dates[dates.length - 1] || null,
        stale: priced.filter(r => r.cells[id].stale).length,
      };
    });

    // Лучший магазин: среди тех, у кого найдено больше всего позиций, — с минимальной суммой.
    // Магазин с неполной корзиной не «выигрывает» только потому, что у него меньше позиций.
    const maxCovered = Math.max(0, ...stores.map(s => s.covered));
    const candidates = stores.filter(s => s.covered === maxCovered && maxCovered > 0);
    const bestStore = candidates.reduce((a, b) => (!a || b.total < a.total ? b : a), null);
    stores.sort((a, b) => b.covered - a.covered || a.total - b.total);

    // «По самым выгодным ценам»: каждая позиция берётся там, где дешевле.
    const priced = rows.filter(r => r.cheapest);
    const counts = {};
    priced.forEach(r => { counts[r.cheapest] = (counts[r.cheapest] || 0) + 1; });
    const mixedTotal = priced.reduce((sum, r) => sum + r.cells[r.cheapest].cost, 0);
    // экономия считается по тем же позициям, что и у лучшего магазина, чтобы сравнивать одно с одним
    let saving = 0;
    if (bestStore) {
      const same = rows.filter(r => r.cells[bestStore.id]);
      saving = bestStore.total - same.reduce((sum, r) => sum + r.cells[r.cheapest].cost, 0);
    }

    return {
      rows, stores,
      bestId: bestStore ? bestStore.id : null,
      mixed: { total: mixedTotal, saving, counts },
      unpriced: rows.filter(r => !r.cheapest).map(r => r.name),
    };
  }

  return { norm, parsePack, normalizeOffer, makeMatcher, prepare, need, isStale, compareBasket, safeUrl, storesWithData };
});
