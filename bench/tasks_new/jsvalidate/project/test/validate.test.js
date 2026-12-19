import { test } from 'node:test';
import assert from 'node:assert/strict';
import { validate } from '../validate.js';

test('valid form has no errors', () => {
  assert.deepEqual(validate({ name: 'Анна', email: 'a@b.ru' }), {});
});
