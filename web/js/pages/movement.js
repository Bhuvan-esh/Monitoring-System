// Attendance log (architecture §12 – entry and exit times per person).
window.pages = window.pages || {};

pages.movement = {
  title: 'Attendance log',
  sub: 'When each person came in and went out today',
  actions: () => `<button id="export-csv" class="btn btn-secondary">${ui.icon('download')} Export CSV</button>`,

  async render(view, actions) {
    const [events, people] = await Promise.all([api.events(), api.people()]);
    const rows = ui.attendance(events, people);
    const inside = rows.filter((r) => r.inside).length;
    const unknown = events.filter((e) => !e.person_id).length;

    view.innerHTML = `
      <div class="space-y-6 fade-in">
        <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
          ${ui.kpi({ label: 'Entries', value: events.filter((e) => e.direction === 'IN').length, icon: 'arrowIn', hint: 'today' })}
          ${ui.kpi({ label: 'Exits', value: events.filter((e) => e.direction === 'OUT').length, icon: 'arrowOut', hint: 'today' })}
          ${ui.kpi({ label: 'In the room now', value: inside, unit: `/ ${people.length}`, icon: 'users' })}
          ${ui.kpi({ label: 'Unrecognised', value: unknown, icon: 'scan', hint: 'need a review' })}
        </div>

        <div class="card overflow-hidden">
          <div class="card-head"><div><div class="card-title">Today by person</div><div class="card-sub">First entry and last exit of the whole day</div></div>
            <a href="#/sessions" class="text-sm font-medium text-brand-600 hover:text-brand-700">Per session →</a></div>
          <table class="data">
            <thead><tr><th>Person</th><th>Group</th><th>First in</th><th>Last out</th><th>Entries</th><th>Status</th></tr></thead>
            <tbody>
              ${rows.map((r) => `
                <tr>
                  <td><div class="flex items-center gap-3">${ui.avatar(r.p.name)}<span class="font-medium text-ink">${ui.esc(r.p.name)}</span>
                    ${r.p.role === 'teacher' ? '<span class="pill pill-violet">Teacher</span>' : ''}</div></td>
                  <td>${ui.esc(r.p.group)}</td>
                  <td class="num">${r.firstIn ? ui.time(r.firstIn) : '<span class="text-stone-300">—</span>'}</td>
                  <td class="num">${r.lastOut ? ui.time(r.lastOut) : '<span class="text-stone-300">—</span>'}</td>
                  <td class="num">${r.entries}</td>
                  <td>${ui.statusPill(r)}</td>
                </tr>`).join('')}
            </tbody>
          </table>
          <div class="px-5 py-3 border-t border-stone-100 text-xs text-stone-500">"Not seen" means no recognised entry. It is never marked absent automatically: the camera may have missed the face.</div>
        </div>

        <div class="card overflow-hidden">
          <div class="card-head flex-wrap">
            <div><div class="card-title">All events</div><div class="card-sub">Every entry and exit the camera recorded</div></div>
            <div class="flex flex-wrap items-center gap-2">
              <div class="relative">
                <span class="absolute left-2.5 top-1/2 -translate-y-1/2 text-stone-400">${ui.icon('search')}</span>
                <input id="f-q" class="input !w-56 !pl-8" placeholder="Search name" />
              </div>
              <div class="seg" id="f-dir"><button class="active" data-v="">All</button><button data-v="IN">Entries</button><button data-v="OUT">Exits</button></div>
              <select id="f-who" class="input !w-40"><option value="">Everyone</option><option value="known">Recognised</option><option value="unknown">Unrecognised</option></select>
            </div>
          </div>
          <table class="data">
            <thead><tr><th>Time</th><th>Event</th><th>Person</th><th>Match confidence</th><th>Track</th><th>Lighting</th><th>Snapshot</th></tr></thead>
            <tbody id="ev-body"></tbody>
          </table>
        </div>
      </div>`;

    const body = view.querySelector('#ev-body');
    const q = view.querySelector('#f-q'), who = view.querySelector('#f-who');
    let dir = '';
    const draw = () => {
      const term = q.value.trim().toLowerCase();
      const list = events.filter((e) =>
        (!dir || e.direction === dir) &&
        (!who.value || (who.value === 'known' ? e.person_id : !e.person_id)) &&
        (!term || (e.person_name || 'unrecognised').toLowerCase().includes(term)));
      body.innerHTML = list.map((e) => `
        <tr>
          <td class="num">${ui.time(e.ts)}</td>
          <td>${ui.dirBadge(e.direction)}</td>
          <td><div class="flex items-center gap-3">${ui.avatar(e.person_name, 'h-7 w-7 text-[10px]')}
            <span class="${e.person_name ? 'font-medium text-ink' : 'text-stone-500'}">${ui.esc(e.person_name || 'Unrecognised')}</span></div></td>
          <td>${ui.score(e.score)}</td>
          <td class="num text-xs text-stone-400">#${e.track_id}</td>
          <td>${ui.lightBadge(e.light)}</td>
          <td>${e.snapshot ? `<a class="text-brand-600 font-medium" href="${ui.esc(e.snapshot)}">View</a>` : '<span class="text-xs text-stone-400">After backend</span>'}</td>
        </tr>`).join('') || `<tr><td colspan="7">${ui.empty('No events match')}</td></tr>`;
    };
    q.addEventListener('input', draw);
    who.addEventListener('input', draw);
    view.querySelectorAll('#f-dir button').forEach((b) => b.addEventListener('click', () => {
      dir = b.dataset.v;
      view.querySelectorAll('#f-dir button').forEach((x) => x.classList.toggle('active', x === b));
      draw();
    }));
    draw();

    actions.querySelector('#export-csv').addEventListener('click', () => {
      const lines = [['person', 'group', 'first_in', 'last_out', 'entries', 'status']];
      rows.forEach((r) => lines.push([
        r.p.name, r.p.group, r.firstIn || '', r.lastOut || '', r.entries,
        !r.seen ? 'not seen' : r.inside ? 'in room' : 'left',
      ]));
      const csv = lines.map((l) => l.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n');
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
      a.download = `attendance-${new Date().toISOString().slice(0, 10)}.csv`;
      a.click();
      URL.revokeObjectURL(a.href);
    });
  },
};
