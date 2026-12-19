export class Cart {
  constructor() {
    this.lines = [];
  }

  add(name, price, qty = 1) {
    if (price < 0 || qty <= 0) throw new Error('bad line');
    const line = this.lines.find((l) => l.name === name);
    if (line) line.qty += qty;
    else this.lines.push({ name, price, qty });
  }

  subtotal() {
    return this.lines.reduce((sum, l) => sum + l.price * l.qty, 0);
  }

  total() {
    return Math.round(this.subtotal() * 100) / 100;
  }
}
