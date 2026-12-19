import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Cart } from './cart.js';
import { parseCoupon } from './coupons.js';

test('parseCoupon', () => {
  assert.deepEqual(parseCoupon('SALE10'), { type: 'percent', value: 10 });
  assert.deepEqual(parseCoupon('minus200'), { type: 'fixed', value: 200 });
  for (const bad of ['SALE0', 'SALE95', 'MINUS', 'FREE', '', 'SALE1O']) assert.throws(() => parseCoupon(bad), bad);
});

test('percent coupon', () => {
  const c = new Cart();
  c.add('tea', 99.99, 3);
  c.applyCoupon('sale15');
  assert.equal(c.total(), 254.97);
});

test('fixed coupon never below zero', () => {
  const c = new Cart();
  c.add('tea', 150);
  c.applyCoupon('MINUS200');
  assert.equal(c.total(), 0);
  const d = new Cart();
  d.add('tea', 500);
  d.applyCoupon('MINUS200');
  assert.equal(d.total(), 300);
});

test('one coupon per cart', () => {
  const c = new Cart();
  c.add('tea', 100);
  c.applyCoupon('SALE10');
  assert.throws(() => c.applyCoupon('MINUS5'));
  assert.throws(() => new Cart().applyCoupon('BAD'));
});
