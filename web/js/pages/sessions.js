// Sessions (architecture §7 step 5, reshaped by the §12 scope change):
// each lecture slot, when each person was in the room during it, and the evidence behind that.
// No present/absent marking: the marking rules are still undecided (§13).
window.pages = window.pages || {};

pages.sessions = {
  title: 'Sessions',
  sub: "Today's lectures, who was in the room for each, and the evidence behind it",

  async render(view) {
    const [sessions, events, people, sightings, health] = await Promise.all([
      api.sessions(), api.events(), api.people(), api.sightings(), api.health(),
    ]);
    const now = Date.now();
    const status = (s) => {
      const a = new Date(s.starts_at).getTime(), b = new Date(s.ends_at).getTime();
      return now < a ? 'upcoming' : now > b ? 'finished' : 'live';
    };
    const statusPill = {
      live: '<span class="pill pill-green"><span class="dot"></span>Live</span>',
      finished: '<span class="pill pill-gray">Finished</span>',
      upcoming: '<span class="pill pill-blue">Upcoming</span>',
    };
    const current = sessions.find((s) => status(s) === 'live') || sessions.filter((s) => status(s) === 'finished').pop() || sessions[0];
    let selected = current.id;
    let openRow = null;

    view.innerHTML = `
      <div class="grid grid-cols-1 xl:grid-cols-[320px_1fr] gap-4 fade-in">
        <div class="space-y-3" id="s-list"></div>
        <div id="s-detail"></div>
      </div>`;

    const list = view.querySelector('#s-list');
    const detail = view.querySelector('#s-detail');

    const coverage = (s) => {
      const a = new Date(s.starts_at).getTime(), b = Math.min(new Date(s.ends_at).getTime(), now);
      const mins = health.filter((h) => { const t = new Date(h.ts).getTime(); return t >= a && t <= b; });
      if (!mins.length) return null; // no health data for that window (older than 3 h in the demo)
      return Math.round((mins.filter((h) => h.status === 'ok').length / mins.length) * 100);
    };

    const drawList = () => {
      list.innerHTML = sessions.map((s) => {
        const st = status(s);
        const seen = st === 'upcoming' ? 0 : ui.sessionSummary(s, events, people, sightings).filter((r) => r.seen).length;
        return `
          <button data-id="${s.id}" class="card w-full text-left p-4 transition ${s.id === selected ? '!border-brand-500 ring-2 ring-brand-100' : 'hover:border-stone-300'}">
            <div class="flex items-start justify-between gap-2">
              <div>
                <div class="font-semibold">${ui.esc(s.title)}</div>
                <div class="text-xs text-stone-500 num mt-0.5">${ui.time(s.starts_at)} – ${ui.time(s.ends_at)} · ${ui.esc(s.group)}</div>
              </div>
              ${statusPill[st]}
            </div>
            <div class="mt-3 flex items-center gap-2 text-xs text-stone-500">
              ${ui.icon('users', 'h-3.5 w-3.5')}
              ${st === 'upcoming' ? 'Not started' : `<span><span class="font-semibold text-ink num">${seen}</span> of ${people.length} seen</span>`}
            </div>
          </button>`;
      }).join('');
      list.querySelectorAll('button[data-id]').forEach((b) => b.addEventListener('click', () => {
        selected = +b.dataset.id; openRow = null; drawList(); drawDetail();
      }));
    };

    const drawDetail = () => {
      const s = sessions.find((x) => x.id === selected);
      const st = status(s);
      const a = new Date(s.starts_at).getTime(), b = new Date(s.ends_at).getTime();
      const rows = ui.sessionSummary(s, events, people, sightings).sort((x, y) => (y.minutes - x.minutes));
      const seen = rows.filter((r) => r.seen).length;
      const cov = coverage(s);
      const pct = (t) => ((t - a) / (b - a)) * 100;

      detail.innerHTML = `
        <div class="card overflow-hidden fade-in">
          <div class="card-head">
            <div>
              <div class="flex items-center gap-2"><span class="card-title text-base">${ui.esc(s.title)}</span>${statusPill[st]}</div>
              <div class="card-sub num">${ui.time(s.starts_at)} – ${ui.time(s.ends_at)} · ${ui.esc(s.teacher)} · ${ui.esc(s.room)}</div>
            </div>
            <button id="s-export" class="btn btn-secondary">${ui.icon('download')} Export</button>
          </div>
          <div class="grid grid-cols-3 divide-x divide-stone-100 border-b border-stone-100">
            <div class="px-5 py-4"><div class="kpi-label">Seen in room</div><div class="text-xl font-semibold num mt-1">${seen} <span class="text-sm text-stone-400 font-normal">/ ${people.length}</span></div></div>
            <div class="px-5 py-4"><div class="kpi-label">Camera coverage</div><div class="text-xl font-semibold num mt-1">${cov == null ? '<span class="text-stone-400 text-sm font-normal">no data</span>' : cov + '%'}</div></div>
            <div class="px-5 py-4"><div class="kpi-label">Entries &amp; exits</div><div class="text-xl font-semibold num mt-1">${rows.reduce((n, r) => n + r.events.length, 0)}</div></div>
          </div>
          ${st === 'upcoming' ? ui.empty('This session has not started yet.') : `
          <table class="data">
            <thead><tr><th>Person</th><th class="w-[38%]">Time in room</th><th>First in</th><th>Last out</th><th>Minutes</th><th></th></tr></thead>
            <tbody>
              ${rows.map((r) => `
                <tr class="cursor-pointer" data-pid="${r.p.id}">
                  <td><div class="flex items-center gap-3">${ui.avatar(r.p.name)}<span class="font-medium text-ink">${ui.esc(r.p.name)}</span></div></td>
                  <td>
                    <div class="relative h-2.5 rounded-full bg-stone-100 overflow-hidden">
                      ${r.parts.map(([x, y]) => `<span class="absolute top-0 h-full bg-brand-500 rounded-full" style="left:${pct(x)}%;width:${Math.max(0.8, pct(y) - pct(x))}%"></span>`).join('')}
                      ${st === 'live' ? `<span class="absolute top-0 h-full w-px bg-ink" style="left:${pct(now)}%"></span>` : ''}
                    </div>
                  </td>
                  <td class="num">${r.firstIn ? ui.time(r.firstIn) : '<span class="text-stone-300">—</span>'}</td>
                  <td class="num">${r.lastOut && !(st === 'live' && r.lastOut >= now - 60000) ? ui.time(r.lastOut) : r.seen ? '<span class="pill pill-green">In room</span>' : '<span class="text-stone-300">—</span>'}</td>
                  <td class="num">${r.seen ? r.minutes : '<span class="pill pill-gray">Not seen</span>'}</td>
                  <td class="text-stone-400 text-right">${openRow === r.p.id ? '▴' : '▾'}</td>
                </tr>
                ${openRow === r.p.id ? `<tr><td colspan="6" class="!bg-canvas !p-0">${evidence(r)}</td></tr>` : ''}`).join('')}
            </tbody>
          </table>
          <div class="px-5 py-3 border-t border-stone-100 text-xs text-stone-500">
            Click a person to see the evidence. "Not seen" is not "absent": no attendance rule has been agreed yet, and minutes the camera was down or too dark are not covered.
          </div>`}
        </div>`;

      detail.querySelectorAll('tr[data-pid]').forEach((tr) => tr.addEventListener('click', () => {
        const id = +tr.dataset.pid;
        openRow = openRow === id ? null : id;
        drawDetail();
      }));
      detail.querySelector('#s-export').addEventListener('click', () => exportCsv(s, rows));
    };

    function evidence(r) {
      if (!r.seen && !r.sightings.length) {
        return `<div class="px-6 py-5 text-sm text-stone-500">No entry, exit or face match recorded for ${ui.esc(r.p.name)} during this session.</div>`;
      }
      return `
        <div class="px-6 py-5 grid grid-cols-1 lg:grid-cols-[180px_1fr] gap-6">
          <div>
            <div class="text-xs font-medium text-stone-500 mb-2">Best face match</div>
            ${r.best ? `${ui.crop(r.p.name, r.best.light)}
              <div class="mt-2 flex items-center justify-between">${ui.score(r.best.score)}<span class="text-xs text-stone-400 num">${ui.time(r.best.ts)}</span></div>
              <div class="text-xs text-stone-400 mt-1">${r.sightings.length} face match${r.sightings.length === 1 ? '' : 'es'} in this session</div>`
              : '<div class="text-xs text-stone-400">No clear face captured.</div>'}
          </div>
          <div>
            <div class="text-xs font-medium text-stone-500 mb-2">Entries and exits</div>
            ${r.events.length ? `
            <table class="data bg-white rounded-lg overflow-hidden border border-line">
              <thead><tr><th>Time</th><th>Event</th><th>Confidence</th><th>Track</th><th>Lighting</th><th>Snapshot</th></tr></thead>
              <tbody>${r.events.slice().sort((x, y) => x.ts.localeCompare(y.ts)).map((e) => `
                <tr><td class="num">${ui.time(e.ts)}</td><td>${ui.dirBadge(e.direction)}</td><td>${ui.score(e.score)}</td>
                  <td class="num text-xs text-stone-400">#${e.track_id}</td><td>${ui.lightBadge(e.light)}</td>
                  <td>${e.snapshot ? `<a class="text-brand-600 font-medium" href="${ui.esc(e.snapshot)}">View</a>` : '<span class="text-xs text-stone-400">After backend</span>'}</td></tr>`).join('')}
              </tbody>
            </table>` : '<div class="text-sm text-stone-500">Already in the room when the session started; no movement during it.</div>'}
          </div>
        </div>`;
    }

    function exportCsv(s, rows) {
      const lines = [['session', 'person', 'first_in', 'last_out', 'minutes_in_room', 'face_matches']];
      rows.forEach((r) => lines.push([
        s.title, r.p.name,
        r.firstIn ? new Date(r.firstIn).toISOString() : '', r.lastOut ? new Date(r.lastOut).toISOString() : '',
        r.minutes, r.sightings.length,
      ]));
      const csv = lines.map((l) => l.map((v) => `"${String(v).replace(/"/g, '""')}"`).join(',')).join('\n');
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
      link.download = `session-${s.id}-${new Date().toISOString().slice(0, 10)}.csv`;
      link.click();
      URL.revokeObjectURL(link.href);
    }

    drawList();
    drawDetail();
  },
};
