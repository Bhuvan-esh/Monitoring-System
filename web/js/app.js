// Hash router: #/overview, #/live, #/movement, #/health, #/people, #/sightings, #/settings
(() => {
  const view = document.getElementById('view');
  const title = document.getElementById('page-title');
  const sub = document.getElementById('page-sub');
  const crumb = document.getElementById('crumb');
  const actions = document.getElementById('page-actions');
  let cleanup = null;
  let seq = 0;

  // sidebar icons
  document.querySelectorAll('#nav .nav-link').forEach((a) => {
    a.insertAdjacentHTML('afterbegin', ui.icon(a.dataset.icon));
  });

  async function route() {
    const name = location.hash.replace(/^#\/?/, '') || 'overview';
    const key = pages[name] ? name : 'overview';
    const page = pages[key];
    const mine = ++seq;
    if (typeof cleanup === 'function') cleanup();
    cleanup = null;

    document.querySelectorAll('#nav .nav-link').forEach((a) => a.classList.toggle('active', a.dataset.route === key));
    title.textContent = page.title;
    crumb.textContent = page.title;
    sub.textContent = page.sub;
    actions.innerHTML = page.actions ? page.actions() : '';
    view.innerHTML = '<div class="text-sm text-stone-400">Loading…</div>';

    try {
      const c = await page.render(view, actions);
      if (mine !== seq) { if (typeof c === 'function') c(); return; } // navigated away meanwhile
      cleanup = c;
    } catch (err) {
      console.error(err);
      view.innerHTML = `<div class="card p-6 text-sm text-red-700">Could not load this page: ${ui.esc(err.message)}</div>`;
    }
  }

  // header date + clock
  document.getElementById('today').textContent =
    'Today, ' + new Date().toLocaleDateString([], { day: 'numeric', month: 'short', year: 'numeric' });
  const clock = document.getElementById('clock');
  const tick = () => (clock.textContent = new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
  tick(); setInterval(tick, 10000);

  if (!api.isMock) {
    document.getElementById('backend-label').textContent = 'Connected · live data';
    document.getElementById('demo-pill').remove();
  }

  window.addEventListener('hashchange', route);
  route();
})();
