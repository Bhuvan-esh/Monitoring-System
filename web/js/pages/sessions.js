// Sessions – each stay of a faculty member, from check-in to check-out, with the breaks in between.
// The backend works the sessions out; this page only shows them. A missing exit time is never filled in.
window.pages = window.pages || {};

pages.sessions = {
  title: 'Sessions',
  sub: 'Each stay from check-in to check-out, with the breaks taken',
  actions: () => `<input id="s-day" type="date" class="input !w-40" aria-label="Day" />
    <button id="s-export" class="btn btn-secondary">${ui.icon('download')} Export CSV</button>`,

  STATUS: {
    open: '<span class="pill pill-green"><span class="dot"></span>Inside</span>', on_break: '<span class="pill pill-blue">On break</span>',
    closed: '<span class="pill pill-gray">Finished</span>', needs_review: '<span class="pill pill-amber">No exit recorded</span>',
  },

  async render(view, actions) {
    const today = ui.dayOf(Date.now());
    const day = actions.querySelector('#s-day');
    day.value = day.max = today;
    const pick = { id: null };
    let latest = null;
    const [first, stop, refresh] = ui.live(async () => {
      const chosen = day.value || today;
      const [sessions, events, schedule] = await Promise.all([api.sessions({ day: chosen }), api.events({ day: chosen }), api.schedule()]);
      return { sessions, events, schedule, chosen, minute: chosen === today ? Math.floor(Date.now() / 60000) : 0 };
    }, (data, isFirst) => { latest = data; pages.sessions.draw(view, data, isFirst, pick, refresh); });
    day.addEventListener('change', () => { pick.id = null; refresh(); });
    actions.querySelector('#s-export').addEventListener('click', () => ui.download(`sessions-${latest.chosen}.csv`, [
      ['faculty id', 'name', 'check-in', 'check-out', 'status', 'breaks', 'minutes on break'],
      ...latest.sessions.map((s) => {
        const breaks = pages.sessions.breaks(s, latest.events);
        return [s.faculty_id, s.person_name, ui.time(s.check_in_at), s.check_out_at && ui.time(s.check_out_at), s.status.replace('_', ' '), breaks.length,
          Math.round(breaks.reduce((n, b) => n + (b.to ? b.to - b.from : 0), 0) / 60000)];
      }),
    ]));
    await first;
    return stop;
  },

  // From a break exit to the return. `to` is null while the person has not come back.
  breaks(session, events) {
    const out = [];
    for (const e of events.filter((x) => x.session_id === session.id && x.verification_status !== 'rejected').sort((a, b) => a.ts.localeCompare(b.ts))) {
      if (e.event_type === 'BREAK_EXIT' && (!out.length || out[out.length - 1].to)) out.push({ from: new Date(e.ts).getTime(), to: null });
      else if (e.direction === 'IN' && out.length && !out[out.length - 1].to) out[out.length - 1].to = new Date(e.ts).getTime();
    }
    return out;
  },

  draw(view, { sessions, events, schedule, chosen }, isFirst, pick, refresh) {
    const now = Date.now();
    const day = ui.hours(schedule, chosen);
    const hours = !day ? 'No timetable entered' : !day.working ? day.note || 'Not a working day'
      : `${ui.time(day.start)} – ${ui.time(day.end)}${day.breaks.length ? ' · break ' + day.breaks.map(([a, b]) => `${ui.time(a)} – ${ui.time(b)}`).join(', ') : ''}`;
    if (!sessions.length) {
      view.innerHTML = `<div class="card">${ui.empty('No sessions on this day')}</div>`;
      return;
    }
    const s = sessions.find((x) => x.id === pick.id) || sessions[0];
    const from = new Date(s.check_in_at).getTime();
    const to = s.check_out_at ? new Date(s.check_out_at).getTime() : null;
    const running = s.status === 'open' || s.status === 'on_break';
    const breaks = pages.sessions.breaks(s, events);
    const own = events.filter((e) => e.session_id === s.id).sort((a, b) => a.ts.localeCompare(b.ts));
    const finished = breaks.filter((b) => b.to || running).reduce((n, b) => n + ((b.to || now) - b.from), 0);
    // The bar: working hours, widened when the person came earlier or left later.
    const a = Math.min(from, day?.working ? day.start : from);
    const b = Math.max(to || (running ? now : from), day?.working ? day.end : 0, from + 60000);
    const bar = (x, y, cls, title) => `<div class="absolute top-0 h-full ${cls}" style="left:${((x - a) / (b - a)) * 100}%;width:${Math.max(.4, ((y - x) / (b - a)) * 100)}%" title="${title}"></div>`;

    view.innerHTML = `
      <div class="grid grid-cols-1 xl:grid-cols-[320px_1fr] gap-4 ${isFirst ? 'fade-in' : ''}">
        <div class="space-y-3 max-h-[75vh] overflow-y-auto pr-1" id="s-list">
          ${sessions.map((x) => `
          <button data-id="${x.id}" class="card w-full text-left p-4 transition ${x.id === s.id ? '!border-brand-500 ring-2 ring-brand-100' : 'hover:border-stone-300'}">
            <div class="flex items-start justify-between gap-2">
              <div class="flex items-center gap-3 min-w-0">${ui.avatar(x.person_name)}
                <div class="min-w-0"><div class="font-semibold truncate">${ui.esc(x.person_name)}</div>
                <div class="text-xs text-stone-500 num mt-0.5">${ui.time(x.check_in_at)} – ${x.check_out_at ? ui.time(x.check_out_at) : '…'} · ${ui.esc(x.faculty_id)}</div></div>
              </div>
              ${pages.sessions.STATUS[x.status]}
            </div>
          </button>`).join('')}
        </div>
        <div>
          <div class="card overflow-hidden">
            <div class="card-head">
              <div>
                <div class="flex items-center gap-2"><span class="card-title text-base">${ui.esc(s.person_name)}</span>${pages.sessions.STATUS[s.status]}</div>
                <div class="card-sub num">${ui.date(from, { weekday: 'long', day: 'numeric', month: 'long' })} · ${ui.esc(hours)}</div>
              </div>
              <a href="#/movement?day=${chosen}&person=${s.person_id}" class="btn btn-secondary">${ui.icon('list')} Whole day</a>
            </div>
            <div class="grid grid-cols-2 lg:grid-cols-4 divide-x divide-stone-100 border-b border-stone-100">
              ${[['Check-in', ui.time(from)], ['Check-out', to ? ui.time(to) : running ? 'still inside' : 'not recorded'],
                ['Time inside', to || running ? ui.duration((to || now) - from - finished) : '—'],
                ['Breaks', breaks.length ? `${breaks.length} · ${ui.duration(finished)}` : 'none']].map(([k, v]) => `
              <div class="px-5 py-4"><div class="kpi-label">${k}</div><div class="text-xl font-semibold num mt-1">${v}</div></div>`).join('')}
            </div>
            <div class="p-5 border-b border-stone-100">
              <div class="relative h-7 rounded-lg bg-stone-100 overflow-hidden">
                ${bar(from, to || (running ? now : from), 'bg-brand-500', 'Inside')}
                ${breaks.filter((x) => x.to || running).map((x) => bar(x.from, x.to || now, 'bg-sky-300', 'On break')).join('')}
              </div>
              <div class="mt-1.5 flex justify-between text-xs text-stone-400 num"><span>${ui.time(a)}</span><span>${ui.time(b)}</span></div>
              <div class="mt-2 flex gap-4 text-xs text-stone-500">
                <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-sm bg-brand-500"></span>Inside</span>
                <span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-sm bg-sky-300"></span>On break</span></div>
            </div>
            <div class="table-wrap"><table class="data">
              <thead><tr><th>Time</th><th>Event</th><th>Match confidence</th><th>Status</th><th></th></tr></thead>
              <tbody>${own.map((e) => `
                <tr><td class="num">${ui.time(e.ts)}</td><td>${ui.typeBadge(e)}</td><td>${ui.score(e.score)}</td><td>${ui.reviewPill(e.verification_status)}</td>
                  <td>${api.can('approver') ? `<button type="button" class="text-brand-600 font-medium" data-review="${e.id}">Details</button>` : ''}</td></tr>`).join('')}
              </tbody></table></div>
            ${s.status === 'needs_review' ? `<div class="px-5 py-3 border-t border-stone-100 text-xs text-stone-500">The day ended without a recorded exit.
              The exit may have been missed, so no time was filled in.</div>` : ''}
          </div>
        </div>
      </div>`;
    const list = view.querySelector('#s-list');
    list.querySelectorAll('[data-id]').forEach((x) => x.addEventListener('click', () => {
      pick.id = +x.dataset.id;
      const at = list.scrollTop;
      pages.sessions.draw(view, { sessions, events, schedule, chosen }, false, pick, refresh);
      view.querySelector('#s-list').scrollTop = at;
    }));
    view.querySelectorAll('[data-review]').forEach((x) => x.addEventListener('click', () => {
      const e = own.find((y) => y.id === +x.dataset.review);
      openReview(e.id, e.ts, refresh);
    }));
  },
};
