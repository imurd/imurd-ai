// Appended to a copy of index.html by the judge. Runs at phone width and reports through the console.
window.addEventListener('load', () => {
  const visible = (el) => !!el && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden' && el.getClientRects().length > 0;
  const cards = () => [...document.querySelectorAll('#gallery [data-tag]')];
  const shown = () => cards().filter(visible).length;
  const r = {};
  r.cards = cards().length === 5;
  const button = (tag) => document.querySelector(`button[data-tag="${tag}"]`);
  r.buttons = !!button('all') && !!button('свадьбы') && !!button('портреты') && !!button('события');
  if (r.buttons && r.cards) {
    button('портреты').click();
    r.filter = shown() === 2 && cards().filter(visible).every((c) => c.dataset.tag === 'портреты');
    button('all').click();
    r.all = shown() === 5;
    cards()[1].click();
    const viewer = document.getElementById('viewer');
    r.viewer = visible(viewer) && viewer.textContent.includes('Портрет в студии');
    document.getElementById('close-viewer')?.click();
    r.closeButton = !visible(document.getElementById('viewer'));
    cards()[0].click();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    r.escape = !visible(document.getElementById('viewer'));
  }
  r.noScroll = document.documentElement.scrollWidth <= window.innerWidth + 1;
  console.log('HIDDEN-RESULT ' + JSON.stringify(r));
});
