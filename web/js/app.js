// Sign-in, then the hash router: #/overview, #/live, #/movement, … A query may follow: #/movement?day=2027-01-31
(() => {
  const el = (id) => document.getElementById(id);
  const view = el('view'), actions = el('page-actions');
  let cleanup = null;
  let seq = 0;
  let stopStatus = () => {};

  document.querySelectorAll('#nav .nav-link').forEach((a) => a.insertAdjacentHTML('afterbegin', ui.icon(a.dataset.icon)));

  const leave = () => { if (typeof cleanup === 'function') cleanup(); cleanup = null; };

  async function route() {
    if (!api.user) return;
    const [name, query] = location.hash.replace(/^#\/?/, '').split('?');
    const key = pages[name] ? name : 'overview';
    const page = pages[key];
    const mine = ++seq;
    leave();

    document.querySelectorAll('#nav .nav-link').forEach((a) => a.classList.toggle('active', a.dataset.route === key));
    el('page-title').textContent = page.title;
    el('crumb').textContent = page.title;
    el('page-sub').textContent = page.sub;
    if (page.role && !api.can(page.role)) {
      actions.innerHTML = '';
      view.innerHTML = `<div class="card p-6 text-sm text-stone-600">This page needs the ${page.role} role.</div>`;
      return;
    }
    actions.innerHTML = page.actions ? page.actions() : '';
    view.innerHTML = '<div class="text-sm text-stone-400">Loading…</div>';

    try {
      const c = await page.render(view, actions, new URLSearchParams(query));
      if (mine !== seq) { if (typeof c === 'function') c(); return; } // navigated away meanwhile
      cleanup = c;
    } catch (err) {
      if (mine !== seq) return;
      console.error(err);
      view.innerHTML = `<div class="card p-6 text-sm text-red-700">Could not load this page: ${ui.esc(err.message)}
        <button type="button" class="btn btn-secondary btn-small ml-3" id="again">Try again</button></div>`;
      view.querySelector('#again').addEventListener('click', route);
    }
  }

  // ---------- header and side bar ----------
  const tick = () => {
    el('clock').textContent = ui.time(Date.now());
    el('today').textContent = 'Today, ' + ui.date(Date.now(), { day: 'numeric', month: 'short', year: 'numeric' });
  };
  setInterval(tick, 10000);

  const STATUS = {
    online: ['bg-brand-500', 'Camera running'], switched_off: ['bg-stone-300', 'Camera switched off'],
    finished: ['bg-stone-300', 'Recording ended'], offline: ['bg-red-500', 'No camera picture'],
    worker_silent: ['bg-red-500', 'Vision worker not running'],
  };
  function showStatus({ camera, stats }) {
    const [colour, text] = STATUS[camera?.status] || ['bg-stone-300', 'No camera'];
    el('status-dot').className = `h-2 w-2 rounded-full ${colour}`;
    el('status-text').textContent = text;
    el('status-sub').textContent = stats.open_alerts ? `${stats.open_alerts} open alert${stats.open_alerts > 1 ? 's' : ''}` : 'No open alerts';
    el('location').textContent = camera?.room || '—';
    el('crumb-place').textContent = camera?.room || 'Gate';
    el('alert-count').textContent = stats.open_alerts + stats.to_review;
    el('alert-count').classList.toggle('hidden', !(stats.open_alerts + stats.to_review));
  }

  async function open() {
    el('login').classList.add('hidden');
    el('login').innerHTML = '';
    ui.zone = (await api.settings()).college.timezone;
    el('app').classList.remove('hidden');
    el('app').classList.add('flex');
    document.querySelectorAll('[data-role]').forEach((a) => a.classList.toggle('hidden', !api.can(a.dataset.role)));
    el('me-name').textContent = api.user.username;
    el('me-role').textContent = { viewer: 'Viewer', approver: 'Approver', admin: 'Administrator' }[api.user.role];
    document.querySelector('#account summary').textContent = api.user.username.slice(0, 2).toUpperCase();
    tick();
    const [first, stop] = ui.live(async () => {
      const [camera, stats] = await Promise.all([api.camera(), api.today()]);
      return { camera: camera && { status: camera.status, room: camera.room }, stats };
    }, showStatus, 5000);
    stopStatus = stop;
    first.catch((err) => ui.connection(err.status !== 0));
    route();
  }

  // Nothing of the last user stays on the screen.
  function signIn() {
    seq++;
    leave();
    stopStatus();
    api.user = null;
    view.innerHTML = actions.innerHTML = '';
    document.querySelectorAll('dialog').forEach((d) => d.close());
    el('account').open = false;
    el('app').classList.add('hidden');
    el('app').classList.remove('flex');
    el('login').classList.remove('hidden');
    pages.login.render(el('login'), open);
  }
  api.onSignedOut = () => { if (api.user) signIn(); };

  el('sign-out').addEventListener('click', async () => {
    try { await api.logout(); } catch (err) { if (err.status !== 401) { alertBox(err.message); return; } }
    signIn();
  });
  const alertBox = (text) => ui.dialog('Not signed out', `<p class="text-sm">${ui.esc(text)}</p>`);
  el('change-password').addEventListener('click', () => {
    el('account').open = false;
    ui.dialog('Change password', `
      <form class="space-y-4 text-sm">
        <input type="text" autocomplete="username" value="${ui.esc(api.user.username)}" class="hidden" readonly />
        <label class="block"><span class="font-medium text-stone-700">Current password</span>
          <input name="old" type="password" autocomplete="current-password" required class="input mt-1.5" /></label>
        <label class="block"><span class="font-medium text-stone-700">New password</span>
          <input name="new" type="password" autocomplete="new-password" required minlength="12" class="input mt-1.5" />
          <span class="text-xs text-stone-500">At least 12 characters. You are signed out on other computers.</span></label>
        <div id="pw-msg"></div>
        <div class="flex justify-end gap-2"><button type="button" data-close class="btn btn-secondary">Cancel</button><button class="btn btn-primary">Change</button></div>
      </form>`, (d, close) => {
      const form = d.querySelector('form');
      form.addEventListener('submit', (e) => {
        e.preventDefault();
        ui.attempt(form.querySelector('.btn-primary'), d.querySelector('#pw-msg'), async () => {
          await api.changePassword(form.elements.old.value, form.elements.new.value);
          close();
        });
      });
    });
  });
  document.addEventListener('click', (e) => { if (!el('account').contains(e.target)) el('account').open = false; });
  window.addEventListener('hashchange', route);

  api.me().then(open).catch((err) => {
    signIn();
    if (err.status !== 401) document.getElementById('login-msg').textContent = err.message;
  });
})();
