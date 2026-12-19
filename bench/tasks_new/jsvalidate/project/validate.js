export function isEmail(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value).trim());
}

export function validate(form) {
  const errors = {};
  if (!form.name || !form.name.trim()) errors.name = 'Введите имя';
  if (!isEmail(form.email || '')) errors.email = 'Некорректный email';
  return errors;
}
