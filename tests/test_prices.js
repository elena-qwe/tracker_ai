// Запуск: node tests/test_prices.js
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const P = require('../docs/prices.js');

const read = f => JSON.parse(fs.readFileSync(path.join(__dirname, '..', f), 'utf8'));
let passed = 0;
const test = (name, fn) => { fn(); passed++; console.log('ok  ' + name); };

test('нормализация: общие кейсы с Python', () => {
  for (const c of read('tests/normalize_cases.json')) {
    const n = P.normalizeOffer({ title: c.title, price: c.price, pack: c.pack });
    if (c.basis === null) { assert.strictEqual(n, null, c.title); continue; }
    assert.strictEqual(n.basis, c.basis, c.title);
    assert.ok(Math.abs(n.unitPrice - c.unit_price) <= 0.011, `${c.title}: ${n.unitPrice} ≠ ${c.unit_price}`);
  }
});

test('пример из задания: 700 г против 1 кг сравниваются по цене за кг', () => {
  const a = P.normalizeOffer({ title: 'Куриное филе 700 г', price: 329 });
  const b = P.normalizeOffer({ title: 'Филе цыплёнка 1 кг', price: 499 });
  assert.strictEqual(a.unitPrice, 470);
  assert.strictEqual(b.unitPrice, 499);
});

// docs/prices/ не хранится в git (см. .gitignore): на чистом клоне каталога нет, и тесты, которым он нужен, пропускаются.
const hasData = fs.existsSync(path.join(__dirname, '..', 'docs', 'prices', 'catalog.json'));
const catalog = hasData ? read('docs/prices/catalog.json') : null;
const testData = (name, fn) => {
  if (hasData) test(name, fn); else console.log('skip ' + name + ' (нет docs/prices, папка не хранится в git)');
};

testData('сопоставление: длинный алиас побеждает', () => {
  const match = P.makeMatcher(catalog);
  assert.strictEqual(match('Паста томатная 270 г'), 'Томатная паста');
  assert.strictEqual(match('Фузилли 450 г'), 'Паста');
  assert.strictEqual(match('Томаты в собственном соку 400 г'), 'Томаты в собственном соку');
  assert.strictEqual(match('Филе цыплёнка 1 кг'), 'Куриное филе');
  assert.strictEqual(match('Шоколад горький 90 г'), null);
});

testData('демо-файлы: все предложения опознаются и нормализуются, файлы помечены demo', () => {
  const dir = path.join(__dirname, '..', 'docs', 'prices');
  const files = fs.readdirSync(dir).filter(f => !['catalog.json', 'cities.json'].includes(f));
  assert.ok(files.length >= 3);
  for (const f of files) {
    const data = read('docs/prices/' + f);
    assert.strictEqual(data.demo, true, f);
    const { offers, dropped } = P.prepare(data, catalog);
    assert.strictEqual(dropped, 0, `${f}: отброшено ${dropped}`);
    assert.strictEqual(offers.length, data.offers.length);
  }
});

testData('need: перевод единиц рецепта в базовые', () => {
  assert.deepStrictEqual(P.need('Куриное филе', 600, 'г', catalog), { basis: 'kg', amount: 0.6 });
  assert.deepStrictEqual(P.need('Молоко', 1350, 'мл', catalog), { basis: 'l', amount: 1.35 });
  assert.deepStrictEqual(P.need('Яйцо', 6, 'шт', catalog), { basis: 'pcs', amount: 6 });
  assert.deepStrictEqual(P.need('Лук репчатый', 2, 'шт', catalog), { basis: 'kg', amount: 0.22 });
  assert.deepStrictEqual(P.need('Хлеб', 8, 'ломт.', catalog), { basis: 'kg', amount: 0.24 });
  assert.strictEqual(P.need('Куриное филе', 2, 'шт', catalog), null);
  assert.strictEqual(P.need('Нет такого', 1, 'г', catalog), null);
});

// ── корзина ──
const cat = {
  'Куриное филе': { basis: 'kg' }, 'Яйцо': { basis: 'pcs' }, 'Лук репчатый': { basis: 'kg', perUnit: { 'шт': 100 } }, 'Молоко': { basis: 'l' },
};
const off = (store, ingredient, basis, unitPrice, updated = '2026-12-22') => ({ store, ingredient, basis, unitPrice, updated, title: ingredient });
const offers = [
  off('a', 'Куриное филе', 'kg', 400), off('b', 'Куриное филе', 'kg', 450),
  off('a', 'Яйцо', 'pcs', 12), off('b', 'Яйцо', 'pcs', 10),
  off('a', 'Лук репчатый', 'kg', 50),
  off('a', 'Молоко', 'l', 100), off('b', 'Молоко', 'l', 90, '2026-12-01'),
];
const items = [
  { key: '1', name: 'Куриное филе', qty: 500, unit: 'г' }, { key: '2', name: 'Яйцо', qty: 10, unit: 'шт' },
  { key: '3', name: 'Лук репчатый', qty: 2, unit: 'шт' }, { key: '4', name: 'Молоко', qty: 1000, unit: 'мл' },
];
const today = new Date('2026-12-24');
const approx = (x, y) => assert.ok(Math.abs(x - y) < 1e-6, `${x} ≠ ${y}`);

test('корзина: суммы, покрытие и лучший магазин', () => {
  const r = P.compareBasket(items, offers, ['a', 'b'], cat, { today });
  const a = r.stores.find(s => s.id === 'a'), b = r.stores.find(s => s.id === 'b');
  approx(a.total, 430); assert.strictEqual(a.covered, 4);
  approx(b.total, 415); assert.strictEqual(b.covered, 3);
  assert.deepStrictEqual(b.missing, ['Лук репчатый']);
  // у b сумма меньше, но корзина неполная: победителем её не объявляем
  assert.strictEqual(r.bestId, 'a');
  assert.strictEqual(r.stores[0].id, 'a');
});

test('корзина: выгодный вариант по каждой позиции и экономия', () => {
  const r = P.compareBasket(items, offers, ['a', 'b'], cat, { today });
  assert.deepStrictEqual(r.rows.map(x => x.cheapest), ['a', 'b', 'a', 'b']);
  approx(r.mixed.total, 400);
  approx(r.mixed.saving, 30); // 430 у лучшего магазина − 400 по самым выгодным ценам
  assert.deepStrictEqual(r.mixed.counts, { a: 2, b: 2 });
  assert.deepStrictEqual(r.unpriced, []);
});

test('корзина: устаревшие цены и даты обновления', () => {
  const r = P.compareBasket(items, offers, ['a', 'b'], cat, { today });
  const b = r.stores.find(s => s.id === 'b');
  assert.strictEqual(b.stale, 1);               // молоко обновлено 24 дня назад
  assert.strictEqual(b.oldest, '2026-12-01');
  assert.strictEqual(b.newest, '2026-12-22');
  assert.strictEqual(r.rows[3].cells.b.stale, true);
  assert.strictEqual(r.rows[3].cells.a.stale, false);
});

test('корзина: один магазин и позиции без цены', () => {
  const r = P.compareBasket([...items, { key: '5', name: 'Куриное филе', qty: 3, unit: 'шт' }], offers, ['b'], cat, { today });
  assert.strictEqual(r.bestId, 'b');
  assert.deepStrictEqual(r.unpriced.sort(), ['Куриное филе', 'Лук репчатый']);
  assert.strictEqual(P.compareBasket([], offers, ['a'], cat, { today }).bestId, null);
});

test('партнёрские ссылки: http(s) сохраняются, опасные схемы отбрасываются', () => {
  assert.strictEqual(P.safeUrl('https://cpa.example/click?aff=42&p=1'), 'https://cpa.example/click?aff=42&p=1');
  for (const bad of ['javascript:alert(1)', 'data:text/html,x', '//a.b/c', 'https://a b', '', null, undefined, 42]) {
    assert.strictEqual(P.safeUrl(bad), null, String(bad));
  }
  const miniCat = { 'Молоко': { basis: 'l', aliases: ['молоко'] } };
  const { offers: prepared } = P.prepare({ offers: [
    { store: 'a', title: 'Молоко 900 мл', price: 90, url: 'https://cpa.example/m' },
    { store: 'b', title: 'Молоко 1 л', price: 100, url: 'javascript:alert(1)' },
  ] }, miniCat);
  assert.deepStrictEqual(prepared.map(o => o.url), ['https://cpa.example/m', null]);
  const r = P.compareBasket([{ key: '1', name: 'Молоко', qty: 1000, unit: 'мл' }], prepared, ['a', 'b'], miniCat, { today });
  assert.strictEqual(r.rows[0].cells.a.url, 'https://cpa.example/m');
  assert.strictEqual(r.rows[0].cells.b.url, null);
});

test('магазин без данных не ломает расчёт корзины', () => {
  const withData = P.storesWithData(offers);                 // в тестовых предложениях есть только a и b
  assert.deepStrictEqual([...withData].sort(), ['a', 'b']);
  const active = ['a', 'b', 'c'];                            // c — магазин, для которого в городе нет предложений
  const usable = active.filter(id => withData.has(id));
  assert.deepStrictEqual(usable, ['a', 'b']);
  const r = P.compareBasket(items, offers, usable, cat, { today });
  assert.strictEqual(r.bestId, 'a');
  // даже если передать магазин без данных напрямую, расчёт не падает и считает его пустым
  const raw = P.compareBasket(items, offers, ['a', 'c'], cat, { today });
  assert.strictEqual(raw.stores.find(s => s.id === 'c').covered, 0);
  assert.strictEqual(raw.bestId, 'a');
  assert.strictEqual(P.compareBasket(items, offers, ['c'], cat, { today }).bestId, null);
});

console.log(`\n${passed} тестов пройдено`);
