// Settings, part 2: who may use the dashboard. Accounts are switched off, never deleted, so the records of who
// decided what stay complete.
const ROLE_NAMES = { viewer: 'Viewer', approver: 'Approver', admin: 'Administrator' };

async function drawAccounts(box) {
  const users = await api.users();
  box.innerHTML = `
    <div class="card overflow-hidden">
      <div class="card-head"><div><div class="card-title">User accounts</div>
        <div class="card-sub">Viewers see records. Approvers also decide permissions, alerts and reviews. Administrators can do everything.</div></div>
        <button type="button" id="u-new" class="btn btn-secondary">${ui.icon('plus')} Add account</button></div>
      <div class="table-wrap"><table class="data">
        <thead><tr><th>Username</th><th>Role</th><th>Status</th><th>Since</th><th></th></tr></thead>
        <tbody>${users.map((u) => `
          <tr><td class="font-medium text-ink">${ui.esc(u.username)}${u.username === api.user.username ? ' <span class="pill pill-gray ml-1">You</span>' : ''}</td>
            <td><select data-role-of="${u.id}" aria-label="Role of ${ui.esc(u.username)}" class="input !w-40 !py-1.5">${Object.entries(ROLE_NAMES).map(([k, t]) =>
              `<option value="${k}" ${k === u.role ? 'selected' : ''}>${t}</option>`).join('')}</select></td>
            <td>${u.active ? '<span class="pill pill-green">Active</span>' : '<span class="pill pill-gray">Switched off</span>'}</td>
            <td class="num text-stone-500">${ui.date(u.created_at, { day: 'numeric', month: 'short', year: 'numeric' })}</td>
            <td class="text-right whitespace-nowrap"><button type="button" class="text-brand-600 font-medium mr-4" data-password="${u.id}">New password</button>
              <button type="button" class="text-brand-600 font-medium" data-active="${u.id}">${u.active ? 'Switch off' : 'Switch on'}</button></td></tr>`).join('')}
        </tbody></table></div>
      <div id="u-msg" class="px-5 pb-3 empty:hidden"></div>
    </div>`;
  const msg = box.querySelector('#u-msg');
  const user = (id) => users.find((u) => u.id === +id);
  const again = () => drawAccounts(box);

  box.querySelectorAll('[data-role-of]').forEach((el) => el.addEventListener('change', () => ui.attempt(el, msg, async () => {
    const u = user(el.dataset.roleOf);
    try { await api.changeUser(u.id, { role: el.value }); } catch (err) { el.value = u.role; throw err; }
    if (u.username === api.user.username) location.reload(); // the menus depend on my own role
    else await again();
  })));
  box.querySelectorAll('[data-active]').forEach((b) => b.addEventListener('click', () => {
    const u = user(b.dataset.active);
    const change = async () => { await api.changeUser(u.id, { active: !u.active }); if (u.username !== api.user?.username) await again(); };
    if (u.active) ui.confirm(`Switch off ${u.username}?`, 'This person is signed out at once and cannot sign in again until the account is switched on.', 'Switch off', change, true);
    else ui.attempt(b, msg, change);
  }));
  const passwordField = `<label class="block"><span class="font-medium text-stone-700">Password</span>
    <input name="password" type="password" autocomplete="new-password" required minlength="12" maxlength="256" class="input mt-1.5" />
    <span class="text-xs text-stone-500">At least 12 characters. The person can change it after signing in.</span></label>`;
  const formDialog = (title, fields, action, work) => ui.dialog(title, `<form class="space-y-4 text-sm">${fields}<div id="n-msg"></div>
    <div class="flex justify-end gap-2"><button type="button" data-close class="btn btn-secondary">Cancel</button><button class="btn btn-primary" type="submit">${action}</button></div></form>`, (el, close) => {
    const form = el.querySelector('form');
    form.addEventListener('submit', (ev) => {
      ev.preventDefault();
      ui.attempt(form.querySelector('[type=submit]'), el.querySelector('#n-msg'), async () => { await work(form.elements); close(); await again(); });
    });
  });
  box.querySelectorAll('[data-password]').forEach((b) => b.addEventListener('click', () => {
    const u = user(b.dataset.password);
    formDialog(`New password for ${u.username}`, passwordField, 'Set password', (f) => api.setUserPassword(u.id, f.password.value));
  }));
  box.querySelector('#u-new').addEventListener('click', () => formDialog('Add account', `
    <label class="block"><span class="font-medium text-stone-700">Username</span><input name="username" required minlength="2" maxlength="100" autocomplete="off" autocapitalize="none" class="input mt-1.5" /></label>
    ${passwordField}
    <label class="block"><span class="font-medium text-stone-700">Role</span><select name="role" class="input mt-1.5">${Object.entries(ROLE_NAMES).map(([k, t]) => `<option value="${k}">${t}</option>`).join('')}</select></label>`,
  'Add account', (f) => api.addUser({ username: f.username.value, password: f.password.value, role: f.role.value })));
}
