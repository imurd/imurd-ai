// Appended to a copy of index.html by the judge. Runs at phone width and reports through the console.
window.addEventListener('load', () => {
  const visible = (el) => !!el && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden' && el.offsetParent !== null;
  const r = {};
  r.menu = document.querySelectorAll('#menu li').length >= 3;
  const form = document.getElementById('subscribe');
  const email = document.getElementById('email');
  r.form = !!form && !!email && email.type === 'email';
  if (r.form) {
    // A submit event without the browser's own validation: the page has to check the address itself.
    const send = () => form.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
    email.value = 'not-an-email';
    send();
    const error = document.getElementById('email-error');
    r.error = !!error && visible(error) && error.textContent.includes('Введите корректный email');
    r.notThanksYet = !visible(document.getElementById('thanks'));
    email.value = 'guest@example.ru';
    send();
    const thanks = document.getElementById('thanks');
    r.thanks = !!thanks && visible(thanks) && thanks.textContent.includes('Спасибо');
    r.formHidden = !document.body.contains(form) || !visible(form);
  }
  r.noScroll = document.documentElement.scrollWidth <= window.innerWidth + 1;
  console.log('HIDDEN-RESULT ' + JSON.stringify(r));
});
