import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Cart } from '../cart.js';

test('lines with the same name are merged', () => {
  const c = new Cart();
  c.add('tea', 100, 2);
  c.add('tea', 100, 1);
  assert.equal(c.lines.length, 1);
  assert.equal(c.total(), 300);
});

test('bad lines are refused', () => {
  assert.throws(() => new Cart().add('x', -1));
});
