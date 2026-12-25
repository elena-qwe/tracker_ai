// Запуск: node tests/test_bookmarklet.js
// Разбор самой страницы (DOM) проверяется вручную на tests/fixtures/5ka_cards.html; здесь проверяется чистая логика.
const assert = require('assert');
const fs = require('fs');
const path = require('path');
const B = require('../tools/5ka_bookmarklet.js');

let passed = 0;
const test = (name, fn) => { fn(); passed++; console.log('ok  ' + name); };

test('подписи фасовки: цена относится к указанному количеству', () => {
  assert.deepStrictEqual(B.parseCaption('Цена за 100 г'), { value: 100, unit: 'g' });
  assert.deepStrictEqual(B.parseCaption('Цена за 1 кг'), { value: 1, unit: 'kg' });
  assert.deepStrictEqual(B.parseCaption('1.8 кг'), { value: 1.8, unit: 'kg' });
  assert.deepStrictEqual(B.parseCaption('0,9 л'), { value: 0.9, unit: 'l' });
  assert.deepStrictEqual(B.parseCaption('425 мл'), { value: 425, unit: 'ml' });
  assert.deepStrictEqual(B.parseCaption('2\u00a0шт'), { value: 2, unit: 'pcs' });
  for (const bad of ['4,87', '', null, undefined, 'Цена', 'Цена за 0 г', 'до 3 кг', '12 штук']) assert.strictEqual(B.parseCaption(bad), null, String(bad));
});

test('цена: запятая, округление, мусор', () => {
  assert.strictEqual(B.parsePrice('120.40'), 120.4);
  assert.strictEqual(B.parsePrice('59,9'), 59.9);
  for (const bad of ['', null, 'abc', '0', '-5']) assert.strictEqual(B.parsePrice(bad), null, String(bad));
});

test('формат файла совпадает с эталоном для pricing.build (tests/fixtures/bookmarklet_payload.json)', () => {
  const items = [
    { id: '3262406', title: 'Курага', price: 120, pack: { value: 100, unit: 'g' } },
    { id: '29866', title: 'Помело розовое', price: 300, pack: { value: 1, unit: 'kg' } },
    { id: '4195192', title: 'Картофель фри быстрозамороженный, 700г', price: 250, pack: { value: 700, unit: 'g' } },
    { id: '39419', title: 'Фасоль консервированная белая в томатном соусе 400г', price: 140, pack: { value: 425, unit: 'ml' } },
    { id: '3148279', title: 'Авокадо Хасс 2шт.', price: 300, pack: { value: 2, unit: 'pcs' } },
    { id: '5000001', title: 'Товар без фасовки в подписи', price: 60, pack: null },
  ];
  const expected = JSON.parse(fs.readFileSync(path.join(__dirname, 'fixtures', 'bookmarklet_payload.json'), 'utf8'));
  assert.deepStrictEqual(B.buildPayload(items, '2026-12-25'), expected);
});

test('набор копится без дублей, новые записи идут в конец, лишнее отбрасывается с начала', () => {
  const a = [{ id: '1', title: 'a', price: 1 }, { id: '2', title: 'b', price: 2 }];
  const merged = B.merge(a, [{ id: '1', title: 'a', price: 5 }, { id: '3', title: 'c', price: 3 }], '2026-12-25');
  assert.deepStrictEqual(merged.map(i => i.id), ['2', '1', '3']);
  assert.strictEqual(merged[1].price, 5);
  assert.ok(merged.every((i, k) => k === 0 ? !i.updated : i.updated === '2026-12-25'));
  const many = Array.from({ length: 700 }, (_, i) => ({ id: String(i), title: 't', price: 1 }));
  const cut = B.merge([], many, '2026-12-25');
  assert.strictEqual(cut.length, 600);
  assert.strictEqual(cut[0].id, '100');
});

test('сгенерированная закладка: без построчных комментариев и той же логики', () => {
  const src = fs.readFileSync(path.join(__dirname, '..', 'tools', '5ka_bookmarklet.js'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
  assert.ok(!/(^|[^:\w'"\\])\/\/[^\n]*/m.test(src), 'в исходнике появился построчный комментарий: минификатор склеивает строки');
  assert.ok(!/\b(fetch|XMLHttpRequest|sendBeacon|WebSocket)\b/.test(src), 'закладка не должна делать сетевых запросов');
  assert.ok(!/delivery-panel|document\.cookie/.test(src), 'закладка не должна читать адрес доставки и cookie');
});

console.log(`\n${passed} тестов пройдено`);
