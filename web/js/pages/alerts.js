// Alerts and reviews. An alert asks somebody to look; it never says that anyone did wrong.
window.pages = window.pages || {};

const ALERTS = {
  restricted_exit: ['Exit in restricted hours', 'No approved permission covered this exit.'],
  contradiction: ['Contradictory movement', 'This crossing does not fit the one before it. One may have been missed.'],
  late_break_return: ['Late return from a break', 'The return came after the break had ended.'],
  open_at_day_end: ['No exit recorded', 'The day ended while this person was still recorded inside.'],
  camera_fault: ['Camera fault', 'The camera gave no picture.'],
  camera_gap: ['Exit may have been missed', 'The camera was out while this person was recorded inside.'],
  late_message: ['Crossing arrived late', 'It is stored, but does not count until somebody has reviewed it.'],
  crossing_refused: ['Crossings not stored', 'The vision worker kept crossings that the backend refused.'],
  backup_fault: ['No recent backup', 'There has been no good backup for more than 36 hours.'],
};

pages.alerts = {
  title: 'Alerts & reviews',
  sub: 'Movements and faults that need a person to look at them',
  role: 'approver',

  async render(view) {
    const tab = { now: 'alerts' };
    const [first, stop, refresh] = ui.live(async () => {
      const [open, recent, review] = await Promise.all([api.alerts({ status: 'open' }), api.recentAlerts(), api.events({ status: 'needs_review' })]);
      return { open, done: recent.filter((a) => a.status !== 'open'), review };
    }, (data, isFirst) => pages.alerts.draw(view, data, isFirst, tab, refresh));
    await first;
    return stop;
  },

  draw(view, { open, done, review }, isFirst, tab, refresh) {
    const row = (a) => {
      const [title, meaning] = ALERTS[a.alert_type] || [a.alert_type, ''];
      return `
        <li class="px-5 py-4 flex flex-wrap items-center gap-x-4 gap-y-3">
          ${a.person_id ? ui.avatar(a.person_name) : `<span class="h-8 w-8 shrink-0 rounded-full bg-stone-100 text-stone-500 grid place-items-center">${ui.icon('video')}</span>`}
          <div class="min-w-0 flex-1 basis-64">
            <div class="text-sm font-medium">${ui.esc(title)}${a.person_name ? ` · ${ui.esc(a.person_name)}` : ''}</div>
            <div class="text-xs text-stone-500 mt-0.5">${ui.esc(a.status === 'open' ? a.note || meaning : a.note || 'No note')}</div>
          </div>
          <div class="text-xs text-stone-400 num text-right">${ui.when(a.event_ts || a.check_in_at || a.created_at)}
            ${a.resolved_at ? `<div>${a.status} ${ui.when(a.resolved_at)}${a.resolved_by ? ` by ${ui.esc(a.resolved_by)}` : ' by the system'}</div>` : ''}</div>
          ${a.status === 'open' ? `<div class="flex gap-2">
            ${a.event_id ? `<button type="button" class="btn btn-secondary btn-small" data-event="${a.id}">Look at it</button>` : ''}
            <button type="button" class="btn btn-secondary btn-small" data-close-alert="${a.id}">Close alert</button></div>` : ''}
        </li>`;
    };
    const lists = {
      alerts: () => open.map(row).join('') || `<li>${ui.empty('No open alerts')}</li>`,
      review: () => review.map((e) => `
        <li class="px-5 py-4 flex flex-wrap items-center gap-x-4 gap-y-3">
          ${ui.avatar(e.person_name)}
          <div class="min-w-0 flex-1 basis-64">
            <div class="text-sm font-medium">${ui.esc(e.person_name || ui.RESULTS[e.identity_result])}</div>
            <div class="mt-1 flex items-center gap-2">${ui.typeBadge(e)}${ui.lightBadge(e.light)}</div></div>
          <div class="text-xs text-stone-400 num">${ui.when(e.ts)}</div>
          <button type="button" class="btn btn-secondary btn-small" data-review="${e.id}">Review</button>
        </li>`).join('') || `<li>${ui.empty('No crossings to review')}</li>`,
      done: () => done.map(row).join('') || `<li>${ui.empty('Nothing has been closed yet')}</li>`,
    };
    view.innerHTML = `
      <div class="space-y-5 ${isFirst ? 'fade-in' : ''}">
        ${ui.seg('a-tab', [['alerts', `Open alerts (${open.length})`], ['review', `Crossings to review (${review.length})`], ['done', 'Closed']], tab.now)}
        <div class="card"><ul id="a-list" class="divide-y divide-stone-100"></ul></div>
        <p class="text-xs text-stone-500">Every decision is recorded with your name. Pictures of a crossing that turns out to be nobody registered are deleted at once.</p>
      </div>`;
    const list = view.querySelector('#a-list');
    const show = () => { list.innerHTML = lists[tab.now](); };
    show();
    ui.onSeg(view, 'a-tab', (v) => { tab.now = v; show(); });
    list.addEventListener('click', (ev) => {
      const d = ev.target.closest('button')?.dataset;
      if (d?.review) { const e = review.find((x) => x.id === +d.review); openReview(e.id, e.ts, refresh); }
      if (d?.event) { const a = open.find((x) => x.id === +d.event); openReview(a.event_id, a.event_ts, refresh); }
      if (d?.closeAlert) closeAlert(open.find((x) => x.id === +d.closeAlert), refresh);
    });
  },
};

function closeAlert(a, done) {
  const [title, meaning] = ALERTS[a.alert_type] || [a.alert_type, ''];
  ui.dialog(title, `
    <p class="text-sm text-stone-600">${a.person_name ? `${ui.esc(a.person_name)}, ` : ''}${ui.when(a.event_ts || a.check_in_at || a.created_at)}. ${ui.esc(meaning)}</p>
    <label class="block text-sm mt-4"><span class="font-medium text-stone-700">Note</span>
      <textarea id="al-note" rows="3" maxlength="1000" class="input mt-1.5" placeholder="What was found"></textarea></label>
    <div id="al-msg" class="mt-3"></div>
    <div class="mt-5 flex justify-end gap-2">
      <button type="button" class="btn btn-secondary" data-as="dismissed">Dismiss, not relevant</button>
      <button type="button" class="btn btn-primary" data-as="resolved">Mark as resolved</button></div>`, (el, close) => {
    el.querySelectorAll('[data-as]').forEach((b) => b.addEventListener('click', () => ui.attempt(b, el.querySelector('#al-msg'), async () => {
      await api.resolveAlert(a.id, b.dataset.as, el.querySelector('#al-note').value.trim());
      close();
      done();
    })));
  });
}

// One crossing: what the camera recorded, and a person's decision about it. Used by several pages.
async function openReview(id, ts, done) {
  let e, people;
  try {
    [e, people] = await Promise.all([api.event(id, ts), api.people()]);
    if (!e) throw new Error('This crossing is no longer listed.');
  } catch (err) {
    ui.dialog('Crossing', `<p class="text-sm text-red-700">${ui.esc(err.message)}</p>`);
    return;
  }
  const types = { IN: ['CHECK_IN', 'BREAK_RETURN'], OUT: ['CHECK_OUT', 'BREAK_EXIT', 'RESTRICTED_EXIT', 'AUTHORISED_EXIT'] }[e.direction];
  ui.dialog('Crossing at ' + ui.when(e.ts), `
    <div class="grid sm:grid-cols-[240px_1fr] gap-5">
      <div class="rounded-lg overflow-hidden bg-stone-100 min-h-[12rem] grid place-items-center text-xs text-stone-400">
        ${e.snapshot ? `<img src="${ui.esc(e.snapshot)}" alt="Picture of this crossing" class="w-full max-h-96 object-contain" />` : 'No picture kept'}</div>
      <div class="text-sm">
        <dl class="grid grid-cols-2 gap-x-4 gap-y-3">
          ${[['Person', ui.esc(e.person_name || 'Not identified')], ['Face check', ui.RESULTS[e.identity_result]], ['Event', ui.typeBadge(e)], ['Match confidence', ui.score(e.score)],
            ['Status', ui.reviewPill(e.verification_status)], ['Light', ui.lightBadge(e.light)]].map(([k, v]) =>
            `<div><dt class="text-xs text-stone-500">${k}</dt><dd class="mt-0.5 font-medium">${v}</dd></div>`).join('')}
        </dl>
        ${e.counts ? '' : '<p class="mt-3 text-xs text-amber-800">This crossing arrived late and does not count until it is reviewed.</p>'}
      </div>
    </div>
    <div class="mt-5 pt-5 border-t border-stone-100 space-y-4 text-sm">
      <div class="grid sm:grid-cols-2 gap-3">
        <label class="block"><span class="font-medium text-stone-700">Who was it?</span>
          <select id="rv-person" class="input mt-1.5"><option value="">Nobody registered / not known</option>
            ${people.filter((p) => p.active || p.id === e.person_id).map((p) => `<option value="${p.id}" ${p.id === e.person_id ? 'selected' : ''}>${ui.esc(p.name)} (${ui.esc(p.faculty_id)})</option>`).join('')}</select></label>
        <label class="block"><span class="font-medium text-stone-700">What was it?</span>
          <select id="rv-type" class="input mt-1.5"><option value="">Decided by the timetable</option>
            ${types.map((t) => `<option value="${t}" ${t === e.event_type ? 'selected' : ''}>${ui.TYPES[t][0]}</option>`).join('')}</select></label>
      </div>
      <label class="block"><span class="font-medium text-stone-700">Note</span>
        <input id="rv-note" class="input mt-1.5" maxlength="1000" placeholder="Optional" /></label>
      <div id="rv-msg"></div>
      <div class="flex flex-wrap justify-end gap-2">
        <button type="button" id="rv-reject" class="btn btn-danger">This crossing did not happen</button>
        <button type="button" id="rv-save" class="btn btn-primary"></button></div>
    </div>`, (el, close) => {
    const person = el.querySelector('#rv-person'), type = el.querySelector('#rv-type'), save = el.querySelector('#rv-save'), msg = el.querySelector('#rv-msg');
    const personId = () => (person.value ? +person.value : null);
    const changes = () => ({
      ...(personId() !== e.person_id ? { person_id: personId() } : {}),
      ...(personId() && type.value && (type.value !== e.event_type || personId() !== e.person_id) ? { event_type: type.value } : {}),
    });
    const name = () => {
      type.disabled = !personId();
      type.options[0].disabled = personId() === e.person_id && !!e.event_type;
      save.textContent = Object.keys(changes()).length ? 'Save correction' : e.person_id ? 'Confirm as recorded' : 'Confirm: not identified';
    };
    // Another person's crossing means something else, so the timetable decides again unless a type is chosen.
    person.addEventListener('change', () => { type.value = personId() === e.person_id ? e.event_type || '' : ''; name(); });
    type.addEventListener('change', name);
    name();
    const send = (b, decision) => ui.attempt(b, msg, async () => {
      await api.review(e.id, { ...decision, note: el.querySelector('#rv-note').value.trim() || null });
      close();
      done?.();
    });
    save.addEventListener('click', () => {
      const c = changes();
      send(save, Object.keys(c).length ? { decision: 'correct', ...c } : { decision: 'confirm' });
    });
    el.querySelector('#rv-reject').addEventListener('click', (ev) => send(ev.currentTarget, { decision: 'reject' }));
  }, true);
}
