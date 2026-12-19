import { test } from 'node:test';
import assert from 'node:assert/strict';
import { normalizePhone, isAdult, validate } from './validate.js';

test('normalizePhone', () => {
  for (const v of ['8 (912) 345-67-89', '+7 912 3456789', '9123456789', '+7(912)345-67-89']) assert.equal(normalizePhone(v), '+79123456789', v);
  for (const v of ['12345', '8 912 345 67', '+7 912 345 67 890', '', 'телефон']) assert.equal(normalizePhone(v), null, v);
});

test('isAdult', () => {
  const today = new Date(2026, 11, 19);
  assert.equal(isAdult('19.12.2008', today), true);
  assert.equal(isAdult('20.12.2008', today), false);
  assert.equal(isAdult('01.01.1990', today), true);
  assert.equal(isAdult('31.02.2000', today), false);
  assert.equal(isAdult('2000-01-01', today), false);
});

test('validate adds phone and birthDate errors only when given', () => {
  assert.deepEqual(validate({ name: 'Анна', email: 'a@b.ru' }), {});
  const e = validate({ name: 'Анна', email: 'a@b.ru', phone: '123', birthDate: '01.01.2020' });
  assert.equal(e.phone, 'Некорректный телефон');
  assert.equal(e.birthDate, 'Нужно быть старше 18 лет');
  assert.deepEqual(validate({ name: 'Анна', email: 'a@b.ru', phone: '8 912 345 67 89', birthDate: '01.01.1990' }), {});
});
