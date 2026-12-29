// Attendance log – entry and exit times per person, and every crossing of one day.
window.pages = window.pages || {};

pages.movement = {
  title: 'Attendance log',
  sub: 'When each person came in and went out',
  actions: () => `<input id="m-day" type="date" class="input !w-40" aria-label="Day" />
    <button id="export-csv" class="btn btn-secondary">${ui.icon('download')} Export CSV</button>`,

  // The address can name a day and a person: #/movement?day=2027-01-31&person=3
  async render(view, actions, query) {
    const today = ui.dayOf(Date.now());
    const day = actions.querySelector('#m-day');
    day.max = today;
    day.value = /^\d{4}-\d\d-\d\d$/.test(query.get('day')) ? query.get('day') : today;
    const f = { q: '', dir: '', who: '', person: query.get('person') || '', type: '' };
    let rows = [];
    const [first, stop, refresh] = ui.live(async () => {
      const chosen = day.value || today;
      const [events, sessions, people] = await Promise.all([api.events({ day: chosen }), api.sessions({ day: chosen }), api.people()]);
      return { events, sessions, people, isToday: chosen === today };
    }, (data, isFirst) => { rows = pages.movement.draw(view, data, isFirst, f, refresh); });
    day.addEventListener('change', () => refresh());
    actions.querySelector('#export-csv').addEventListener('click', () => ui.download(`movement-${day.value || today}.csv`, [
      ['faculty id', 'name', 'department', 'designation', 'first in', 'last out', 'entries', 'exits', 'status'],
      ...rows.map((r) => [r.p.faculty_id, r.p.name, r.p.department, r.p.designation, r.firstIn && ui.time(r.firstIn), r.lastOut && ui.time(r.lastOut), r.entries, r.exits,
        { open: 'inside', on_break: 'on break', closed: 'outside', needs_review: 'no exit recorded', none: 'not seen' }[r.state]]),
    ]));
    await first;
    return stop;
  },

  draw(view, { events, sessions, people, isToday }, isFirst, f, refresh) {
    const rows = ui.attendance(events, sessions, people);
    const valid = events.filter((e) => e.verification_status !== 'rejected');
    const named = valid.filter((e) => e.person_id);
    const review = events.filter((e) => e.verification_status === 'needs_review').length;
    const typing = document.activeElement?.id; // the lists are drawn again while somebody types

    view.innerHTML = `
      <div class="space-y-6 ${isFirst ? 'fade-in' : ''}">
        <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
          ${ui.kpi({ label: 'Entries', value: named.filter((e) => e.direction === 'IN').length, icon: 'arrowIn', hint: 'by named faculty' })}
          ${ui.kpi({ label: 'Exits', value: named.filter((e) => e.direction === 'OUT').length, icon: 'arrowOut', hint: 'by named faculty' })}
          ${ui.kpi({ label: isToday ? 'Inside now' : 'No exit recorded', value: rows.filter((r) => r.state === (isToday ? 'open' : 'needs_review')).length, unit: `/ ${rows.length}`, icon: 'users' })}
          ${ui.kpi({ label: 'To review', value: review, icon: 'scan', hint: `${valid.length - named.length} not identified` })}
        </div>

        <div class="card overflow-hidden">
          <div class="card-head"><div><div class="card-title">By person</div><div class="card-sub">First entry and last exit of the whole day</div></div>
            <a href="#/sessions" class="text-sm font-medium text-brand-600 hover:text-brand-700">Sessions and breaks →</a></div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>Person</th><th>Faculty ID</th><th>Department</th><th>First in</th><th>Last out</th><th>Entries</th><th>Exits</th><th>Status</th></tr></thead>
            <tbody>
              ${rows.map((r) => `
                <tr>
                  <td><div class="flex items-center gap-3">${ui.avatar(r.p.name)}<button type="button" class="font-medium text-ink hover:text-brand-600" data-person="${r.p.id}" title="Show only this person below">${ui.esc(r.p.name)}</button></div></td>
                  <td class="num">${ui.esc(r.p.faculty_id)}</td>
                  <td>${ui.esc(r.p.department || '—')}</td>
                  <td class="num">${r.firstIn ? ui.time(r.firstIn) : '<span class="text-stone-300">—</span>'}</td>
                  <td class="num">${r.lastOut ? ui.time(r.lastOut) : '<span class="text-stone-300">—</span>'}</td>
                  <td class="num">${r.entries}</td>
                  <td class="num">${r.exits}</td>
                  <td>${ui.statusPill(r)}</td>
                </tr>`).join('') || `<tr><td colspan="8">${ui.empty('No faculty registered yet')}</td></tr>`}
            </tbody>
          </table></div>
          <div class="px-5 py-3 border-t border-stone-100 text-xs text-stone-500">"Not seen" means no recognised crossing. Nobody is marked absent: the camera may have missed the face.</div>
        </div>

        <div class="card overflow-hidden">
          <div class="card-head flex-wrap">
            <div><div class="card-title">All events</div><div class="card-sub">Every crossing of this day. People who are not registered are under Unrecognised faces and count for nobody.</div></div>
            <div class="flex flex-wrap items-center gap-2">
              <div class="relative">
                <span class="absolute left-2.5 top-1/2 -translate-y-1/2 text-stone-400">${ui.icon('search')}</span>
                <input id="f-q" class="input !w-56 !pl-8" placeholder="Search name" value="${ui.esc(f.q)}" />
              </div>
              ${ui.seg('f-dir', [['', 'All'], ['IN', 'Entries'], ['OUT', 'Exits']], f.dir)}
              <select id="f-type" class="input !w-44" aria-label="Event type"><option value="">Every type</option>
                ${Object.entries(ui.TYPES).map(([k, [t]]) => `<option value="${k}">${t}</option>`).join('')}</select>
              <select id="f-person" class="input !w-44" aria-label="Faculty member"><option value="">Everyone</option>
                <option value="unknown">Not identified</option>
                ${people.map((p) => `<option value="${p.id}">${ui.esc(p.name)}</option>`).join('')}</select>
              <select id="f-who" class="input !w-40" aria-label="Review status"><option value="">Any status</option>
                ${[['needs_review', 'Needs review'], ['auto', 'Recorded'], ['confirmed', 'Confirmed'], ['corrected', 'Corrected'], ['rejected', 'Rejected']]
                  .map(([k, t]) => `<option value="${k}">${t}</option>`).join('')}</select>
            </div>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>Time</th><th>Event</th><th>Person</th><th>Match confidence</th><th>Lighting</th><th>Status</th><th>Picture</th></tr></thead>
            <tbody id="ev-body"></tbody>
          </table></div>
        </div>
      </div>`;

    const body = view.querySelector('#ev-body');
    const fields = { q: view.querySelector('#f-q'), type: view.querySelector('#f-type'), person: view.querySelector('#f-person'), who: view.querySelector('#f-who') };
    Object.entries(fields).forEach(([k, el]) => { el.value = f[k]; });
    const draw = () => {
      const term = f.q.trim().toLowerCase();
      const list = events.filter((e) =>
        (!f.dir || e.direction === f.dir) && (!f.type || e.event_type === f.type) && (!f.who || e.verification_status === f.who) &&
        (!f.person || (f.person === 'unknown' ? !e.person_id : e.person_id === +f.person)) &&
        (!term || (e.person_name || 'not identified').toLowerCase().includes(term)));
      body.innerHTML = list.map((e) => `
        <tr>
          <td class="num">${ui.time(e.ts)}</td>
          <td>${ui.typeBadge(e)}</td>
          <td><div class="flex items-center gap-3">${ui.avatar(e.person_name, 'h-7 w-7 text-[10px]')}
            <div><div class="${e.person_name ? 'font-medium text-ink' : 'text-stone-500'}">${ui.esc(e.person_name || ui.RESULTS[e.identity_result])}</div>
              ${e.person_id ? `<div class="text-xs text-stone-500">${ui.esc([e.faculty_id, e.department, e.designation].filter(Boolean).join(' · '))}</div>` : ''}</div></div></td>
          <td>${ui.score(e.score)}</td>
          <td>${ui.lightBadge(e.light)}</td>
          <td>${ui.reviewPill(e.verification_status)}</td>
          <td class="whitespace-nowrap">${api.can('approver')
            ? `<button type="button" class="text-brand-600 font-medium" data-review="${e.id}">${e.verification_status === 'needs_review' ? 'Review' : 'Details'}</button>`
            : e.snapshot ? `<a class="text-brand-600 font-medium" target="_blank" rel="noopener" href="${ui.esc(e.snapshot)}">View</a>` : '<span class="text-stone-300">—</span>'}</td>
        </tr>`).join('') || `<tr><td colspan="7">${ui.empty('No events match')}</td></tr>`;
    };
    body.addEventListener('click', (ev) => {
      const e = events.find((x) => x.id === +ev.target.closest('[data-review]')?.dataset.review);
      if (e) openReview(e.id, refresh);
    });
    Object.entries(fields).forEach(([k, el]) => el.addEventListener('input', () => { f[k] = el.value; draw(); }));
    ui.onSeg(view, 'f-dir', (v) => { f.dir = v; draw(); });
    view.querySelectorAll('[data-person]').forEach((b) => b.addEventListener('click', () => {
      f.person = fields.person.value = b.dataset.person;
      draw();
      fields.person.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }));
    draw();
    if (typing === 'f-q') { fields.q.focus(); fields.q.setSelectionRange(f.q.length, f.q.length); }
    return rows;
  },
};
