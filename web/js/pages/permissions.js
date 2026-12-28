// Permissions – leave, official duty, other permission and emergencies. An approved one turns a restricted exit
// into an authorised one, also when it is approved afterwards.
window.pages = window.pages || {};

pages.permissions = {
  title: 'Permissions',
  sub: 'Requests to leave during working hours, and who decided them',
  role: 'approver',
  KINDS: { permission: 'Permission', leave: 'Leave', official_duty: 'Official duty', emergency: 'Emergency' },
  STATUS: { pending: ['Waiting', 'pill-amber'], approved: ['Approved', 'pill-green'], rejected: ['Rejected', 'pill-red'], cancelled: ['Cancelled', 'pill-gray'] },

  async render(view) {
    const people = (await api.people()).filter((p) => p.active);
    const start = ui.toField(Math.ceil(Date.now() / 900000) * 900000);
    view.innerHTML = `
      <div class="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-4 fade-in">
        <div class="card overflow-hidden self-start">
          <div class="card-head flex-wrap"><div><div class="card-title">Requests</div><div class="card-sub">Newest first</div></div>
            ${ui.seg('p-status', [['', 'All'], ['pending', 'Waiting'], ['approved', 'Approved'], ['rejected', 'Rejected']], '')}</div>
          <ul id="p-list" class="divide-y divide-stone-100"></ul>
        </div>
        <form id="p-form" class="card self-start">
          <div class="card-head"><div><div class="card-title">New request</div><div class="card-sub">It counts only after it is approved</div></div></div>
          <div class="p-5 space-y-4 text-sm">
            <label class="block"><span class="font-medium text-stone-700">Kind</span>
              <select name="kind" class="input mt-1.5">${Object.entries(pages.permissions.KINDS).map(([k, t]) => `<option value="${k}">${t}</option>`).join('')}</select></label>
            <label class="block"><span class="font-medium text-stone-700">Faculty member</span>
              <select name="person" class="input mt-1.5"><option value="">Choose…</option>
                ${people.map((p) => `<option value="${p.id}">${ui.esc(p.name)} (${ui.esc(p.faculty_id)})</option>`).join('')}</select></label>
            <label class="block"><span class="font-medium text-stone-700">From</span><input name="from" type="datetime-local" required value="${start}" class="input mt-1.5" /></label>
            <label class="block"><span class="font-medium text-stone-700">Until</span><input name="to" type="datetime-local" required class="input mt-1.5" /></label>
            <label class="block"><span class="font-medium text-stone-700">Reason</span><textarea name="reason" rows="2" maxlength="1000" class="input mt-1.5"></textarea></label>
            <div id="p-msg"></div>
            <div class="grid grid-cols-2 gap-2">
              <button class="btn btn-secondary" name="save" value="ask">Save as request</button>
              <button class="btn btn-primary" name="save" value="approve">Save and approve</button></div>
          </div>
        </form>
      </div>`;

    const list = view.querySelector('#p-list'), form = view.querySelector('#p-form'), msg = view.querySelector('#p-msg');
    let rows = [], status = '';
    const draw = () => {
      list.innerHTML = rows.filter((r) => !status || r.status === status).map((r) => {
        const [text, cls] = pages.permissions.STATUS[r.status];
        return `<li class="px-5 py-4 flex flex-wrap items-center gap-x-4 gap-y-3">
          ${ui.avatar(r.person_name || 'All')}
          <div class="min-w-0 flex-1 basis-64">
            <div class="text-sm font-medium">${ui.esc(r.person_name || 'Everyone')} · ${pages.permissions.KINDS[r.kind]}</div>
            <div class="text-xs text-stone-500 num mt-0.5">${ui.date(r.starts_at)}, ${ui.time(r.starts_at)} – ${ui.dayOf(r.starts_at) === ui.dayOf(r.ends_at) ? '' : ui.date(r.ends_at) + ', '}${ui.time(r.ends_at)}</div>
            ${r.reason ? `<div class="text-xs text-stone-600 mt-1">${ui.esc(r.reason)}</div>` : ''}
            <div class="text-xs text-stone-400 mt-1">Asked by ${ui.esc(r.created_by || '—')}${r.decided_by ? ` · ${text.toLowerCase()} by ${ui.esc(r.decided_by)}, ${ui.when(r.decided_at)}` : ''}${r.decision_note ? ` · ${ui.esc(r.decision_note)}` : ''}</div>
          </div>
          <span class="pill ${cls}">${text}</span>
          ${r.status === 'pending' ? `<div class="flex gap-2"><button type="button" class="btn btn-secondary btn-small" data-id="${r.id}" data-as="rejected">Reject</button>
            <button type="button" class="btn btn-primary btn-small" data-id="${r.id}" data-as="approved">Approve</button></div>`
            : r.status === 'approved' && new Date(r.ends_at) > Date.now() ? `<button type="button" class="btn btn-secondary btn-small" data-id="${r.id}" data-as="cancelled">Cancel</button>` : ''}
        </li>`;
      }).join('') || `<li>${ui.empty('No requests')}</li>`;
    };
    const [first, stop, refresh] = ui.live(() => api.permissions(), (data) => { rows = data; draw(); }, 5000);
    ui.onSeg(view, 'p-status', (v) => { status = v; draw(); });

    list.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-as]');
      if (!b) return;
      const r = rows.find((x) => x.id === +b.dataset.id), as = b.dataset.as;
      const verb = { approved: 'Approve', rejected: 'Reject', cancelled: 'Cancel permission' }[as];
      ui.dialog(verb, `<p class="text-sm text-stone-600">${ui.esc(r.person_name || 'Everyone')}, ${ui.date(r.starts_at)}, ${ui.time(r.starts_at)} – ${ui.time(r.ends_at)}</p>
        <label class="block text-sm mt-4"><span class="font-medium text-stone-700">Note</span><input id="d-note" class="input mt-1.5" maxlength="1000" placeholder="Optional" /></label>
        <div id="d-msg" class="mt-3"></div>
        <div class="mt-5 flex justify-end gap-2"><button type="button" data-close class="btn btn-secondary">Back</button>
          <button type="button" id="d-yes" class="btn ${as === 'approved' ? 'btn-primary' : 'btn-danger'}">${verb}</button></div>`, (el, close) => {
        const yes = el.querySelector('#d-yes');
        yes.addEventListener('click', () => ui.attempt(yes, el.querySelector('#d-msg'), async () => {
          await api.decidePermission(r.id, as, el.querySelector('#d-note').value.trim());
          close();
          refresh();
        }));
      });
    });

    const { kind, person, from, to, reason } = form.elements;
    // Only an emergency can be for everyone.
    const who = () => { person.options[0].textContent = kind.value === 'emergency' ? 'Everyone' : 'Choose…'; person.required = kind.value !== 'emergency'; };
    kind.addEventListener('change', who);
    who();
    form.addEventListener('submit', (ev) => {
      ev.preventDefault();
      const approve = ev.submitter?.value === 'approve';
      ui.attempt(ev.submitter || form.querySelector('.btn-primary'), msg, async () => {
        const made = await api.addPermission({
          person_id: person.value ? +person.value : null, kind: kind.value, reason: reason.value.trim() || null,
          starts_at: ui.fromField(from.value).toISOString(), ends_at: ui.fromField(to.value).toISOString(),
        });
        to.value = reason.value = '';
        refresh();
        if (approve) await api.decidePermission(made.id, 'approved');
        refresh();
        msg.innerHTML = `<span class="text-brand-700">${approve ? 'Saved and approved.' : 'Saved. It waits for a decision.'}</span>`;
      });
    });
    await first;
    return stop;
  },
};
