const MENU = [
  { name: 'Эспрессо', price: 150 },
  { name: 'Капучино', price: 220 },
  { name: 'Латте', price: 240 },
];

const list = document.getElementById('menu-items');
for (const item of MENU) {
  const li = document.createElement('li');
  li.textContent = `${item.name} — ${item.price} ₽`;
  list.appendChild(li);
}
