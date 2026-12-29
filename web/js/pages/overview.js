// Overview: the landing page. One screen that answers "who is here, is it working, what happened today".
window.pages = window.pages || {};

pages.overview = {
  title: 'Overview',
  sub: 'Today at the gate, as the camera recorded it',
  actions: () => `
    <a href="#/movement" class="btn btn-secondary">${ui.icon('download')} Export report</a>
    <a href="#/live" class="btn btn-primary">${ui.icon('video')} Open live view</a>`,

  async render(view) {
    const [first, stop] = ui.live(async () => {
      const [events, sessions, people, stats, yesterday, schedule, camera] = await Promise.all([
        api.events(), api.sessions(), api.people(), api.today(), api.yesterday(), api.schedule(), api.camera(),
      ]);
      return { events, sessions, people, stats, yesterday, schedule, camera, minute: Math.floor(Date.now() / 60000) };
    }, (data, isFirst) => pages.overview.draw(view, data, isFirst));
    await first;
    return stop;
  },

  draw(view, { events, sessions, people, stats, yesterday, schedule, camera }, isFirst) {
    const rows = ui.attendance(events, sessions, people);
    const { registered, inside, on_break, outside } = stats;
    const notSeen = Math.max(0, registered - inside - on_break - outside);
    const day = ui.hours(schedule, stats.day);
    const now = Date.now();
    const progress = day?.working ? Math.max(0, Math.min(1, (now - day.start) / (day.end - day.start))) : 0;
    const pause = day?.breaks.find(([a, b]) => now >= a && now < b);
    const phase = !day ? ['No timetable', 'pill-amber'] : !day.working ? ['Day off', 'pill-gray']
      : now < day.start ? ['Not started', 'pill-blue'] : now >= day.end ? ['Finished', 'pill-gray'] : pause ? ['Break', 'pill-blue'] : ['Working hours', 'pill-green'];
    const named = events.filter((e) => e.identity_result === 'matched').length;
    const recogRate = events.length ? `${Math.round((named / events.length) * 100)}%` : '—';
    const cameraPill = {
      online: '<span class="pill pill-green"><span class="dot"></span>Online</span>', switched_off: '<span class="pill pill-gray">Switched off</span>',
      finished: '<span class="pill pill-gray">Recording ended</span>', worker_silent: '<span class="pill pill-red">Worker not running</span>',
    }[camera?.status] || '<span class="pill pill-red">No picture</span>';

    view.innerHTML = `
      <div class="space-y-6 ${isFirst ? 'fade-in' : ''}">
        <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          ${ui.kpi({ label: 'Recorded inside', value: inside, unit: `/ ${registered}`, icon: 'users', hint: 'registered faculty' })}
          ${ui.kpi({ label: 'Recorded outside', value: outside + on_break, icon: 'arrowOut',
            hint: `${on_break} on break · ${outside} left today` })}
          ${ui.kpi({ label: 'Entries & exits', value: stats.entries + stats.exits, icon: 'clock',
            delta: ui.delta(stats.entries + stats.exits - yesterday.entries - yesterday.exits, true),
            hint: `${stats.entries} entries · ${stats.exits} exits` })}
          ${ui.kpi({ label: 'Open alerts', value: stats.open_alerts, icon: 'bell',
            hint: stats.to_review ? `${stats.to_review} crossing${stats.to_review > 1 ? 's' : ''} to review` : 'nothing to review' })}
        </div>

        <div class="grid grid-cols-1 xl:grid-cols-3 gap-4">
          <div class="card xl:col-span-2">
            <div class="card-head">
              <div>
                <div class="card-title">Faculty inside</div>
                <div class="card-sub">Named faculty recorded inside through the day</div>
              </div>
              <div class="flex items-center gap-4 text-xs text-stone-500">
                <span class="flex items-center gap-1.5"><span class="h-2 w-2 rounded-full bg-brand-500"></span>Inside</span>
                <span class="flex items-center gap-1.5"><span class="h-3 w-px bg-stone-400"></span>Working hours</span>
              </div>
            </div>
            <div class="p-5 relative" id="chart-wrap"></div>
          </div>

          <div class="card flex flex-col">
            <div class="card-head">
              <div>
                <div class="card-title">College day</div>
                <div class="card-sub">${ui.esc(ui.date(now, { weekday: 'long', day: 'numeric', month: 'long' }))}</div>
              </div>
              <span class="pill ${phase[1]}">${phase[0]}</span>
            </div>
            <div class="p-5 flex-1 flex flex-col">
              ${day?.working ? `
              <div class="text-lg font-semibold num">${ui.time(day.start)} – ${ui.time(day.end)}</div>
              <div class="text-sm text-stone-500 num">${ui.esc(day.note || '')}${day.note && day.breaks.length ? ' · ' : ''}${day.breaks.length
                ? 'Break ' + day.breaks.map(([a, b]) => `${ui.time(a)} – ${ui.time(b)}`).join(', ') : day.note ? '' : 'No breaks'}</div>
              <div class="mt-4">
                <div class="flex justify-between text-xs text-stone-500 num">
                  <span>${ui.time(day.start)}</span><span>${Math.round(progress * 100)}% done</span><span>${ui.time(day.end)}</span>
                </div>
                <div class="mt-1.5 h-1.5 rounded-full bg-stone-100 overflow-hidden"><div class="h-full rounded-full bg-ink" style="width:${progress * 100}%"></div></div>
              </div>` : `<div class="text-sm text-stone-600">${day ? ui.esc(day.note || 'Not a working day.')
                : `Working hours have not been entered, so exits cannot be sorted into breaks and restricted hours.
                  ${api.can('admin') ? '<a href="#/settings" class="font-medium text-brand-600 hover:text-brand-700">Enter them</a>' : ''}`}</div>`}
              <div class="mt-6 flex items-center gap-5">
                ${donut(inside, registered)}
                <div class="space-y-2 text-sm">
                  <div class="flex items-center gap-2"><span class="h-2 w-2 rounded-full bg-brand-500"></span><span class="text-stone-600">Inside</span><span class="ml-auto font-semibold num pl-6">${inside}</span></div>
                  <div class="flex items-center gap-2"><span class="h-2 w-2 rounded-full bg-brand-100"></span><span class="text-stone-600">Came, then left</span><span class="ml-auto font-semibold num pl-6">${outside + on_break}</span></div>
                  <div class="flex items-center gap-2"><span class="h-2 w-2 rounded-full bg-stone-300"></span><span class="text-stone-600">Not seen</span><span class="ml-auto font-semibold num pl-6">${notSeen}</span></div>
                </div>
              </div>
              <a href="#/sessions" class="mt-auto pt-6 text-sm font-medium text-brand-600 hover:text-brand-700 inline-flex items-center gap-1">View all sessions ${ui.icon('external', 'h-3.5 w-3.5')}</a>
            </div>
          </div>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Arrivals</div><div class="card-sub">First recorded entry today</div></div></div>
            <ul class="divide-y divide-stone-100 max-h-[26rem] overflow-y-auto">
              ${rows.slice().sort((a, b) => (a.firstIn || 'z').localeCompare(b.firstIn || 'z')).map((r) => `
                <li class="px-5 py-3 flex items-center gap-3">
                  ${ui.avatar(r.p.name)}
                  <div class="min-w-0 flex-1">
                    <div class="text-sm font-medium truncate">${ui.esc(r.p.name)}</div>
                    <div class="text-xs text-stone-500">${r.firstIn ? 'Arrived ' + ui.time(r.firstIn) : 'No entry recorded'}</div>
                  </div>
                  ${ui.statusPill(r)}
                </li>`).join('') || ui.empty('No faculty registered yet')}
            </ul>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">Recent activity</div><div class="card-sub">Latest crossings at the gate</div></div></div>
            <ol class="px-5 py-4 space-y-4">
              ${events.slice(0, 8).map((e, i, arr) => `
                <li class="relative flex gap-3">
                  ${i < arr.length - 1 ? '<span class="absolute left-[15px] top-8 bottom-[-16px] w-px bg-stone-200"></span>' : ''}
                  <span class="h-8 w-8 shrink-0 rounded-full grid place-items-center ${e.direction === 'IN' ? 'bg-brand-50 text-brand-600' : 'bg-stone-100 text-stone-500'}">
                    ${ui.icon(e.direction === 'IN' ? 'arrowIn' : 'arrowOut', 'h-3.5 w-3.5')}</span>
                  <div class="min-w-0 pt-0.5">
                    <div class="text-sm"><span class="font-medium ${e.person_name ? '' : 'text-stone-500'}">${ui.esc(e.person_name || ui.RESULTS[e.identity_result])}</span>
                      <span class="text-stone-500">${e.direction === 'IN' ? 'entered' : 'left'}</span></div>
                    <div class="text-xs text-stone-400 num">${ui.time(e.ts)}${e.event_type ? ` · ${ui.TYPES[e.event_type][0]}` : ''}</div>
                  </div>
                </li>`).join('') || ui.empty('No crossings yet today')}
            </ol>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">System status</div><div class="card-sub">Camera and recognition quality</div></div></div>
            <dl class="divide-y divide-stone-100 text-sm">
              ${statusRow('Camera', cameraPill)}
              ${statusRow('Light at the gate', ui.lightBadge(camera?.light))}
              ${statusRow('Camera uptime today', `<span class="font-semibold num">${stats.uptime_pct == null ? '—' : stats.uptime_pct + '%'}</span>`)}
              ${statusRow('Faces recognised', `<span class="font-semibold num">${recogRate}</span>`)}
              ${statusRow('Not identified', `<span class="font-semibold num">${stats.unidentified}</span>`)}
              ${statusRow('Unrecognised faces', `<a href="#/unrecognised" class="font-semibold num text-brand-600 hover:text-brand-700">${stats.unrecognised}</a>`)}
            </dl>
            <div class="px-5 py-4 border-t border-stone-100">
              <a href="#/health" class="text-sm font-medium text-brand-600 hover:text-brand-700 inline-flex items-center gap-1">Camera health details ${ui.icon('external', 'h-3.5 w-3.5')}</a>
            </div>
          </div>
        </div>
      </div>`;

    drawOccupancy(view.querySelector('#chart-wrap'), events, day, registered);

    function statusRow(label, value) {
      return `<div class="px-5 py-3 flex items-center justify-between"><dt class="text-stone-500">${label}</dt><dd>${value}</dd></div>`;
    }
  },
};

function donut(value, total) {
  const r = 34, c = 2 * Math.PI * r, frac = total ? value / total : 0;
  return `<div class="relative h-24 w-24 shrink-0">
    <svg viewBox="0 0 80 80" class="h-24 w-24 -rotate-90">
      <circle cx="40" cy="40" r="${r}" fill="none" stroke="#F1EFEA" stroke-width="8"/>
      <circle cx="40" cy="40" r="${r}" fill="none" stroke="#1F8A70" stroke-width="8" stroke-linecap="round"
        stroke-dasharray="${c * frac} ${c}"/>
    </svg>
    <div class="absolute inset-0 grid place-items-center text-center">
      <div><div class="text-xl font-semibold num">${Math.round(frac * 100)}%</div><div class="text-[10px] text-stone-400 -mt-0.5">inside</div></div>
    </div>
  </div>`;
}

// SVG area chart of the named faculty inside, sampled every 5 minutes, with a hover tooltip.
function drawOccupancy(wrap, events, day, enrolled) {
  const asc = events.filter((e) => e.person_id && e.counts && e.verification_status !== 'rejected').sort((a, b) => a.ts.localeCompare(b.ts));
  if (!asc.length) { wrap.innerHTML = ui.empty('Nobody has been recorded yet today'); return; }
  const now = Date.now();
  const step = 5 * 60000;
  const first = Math.min(new Date(asc[0].ts).getTime() - 15 * 60000, now - step);
  const samples = [];
  const here = new Set();
  let i = 0;
  const upTo = (t) => {
    for (; i < asc.length && new Date(asc[i].ts).getTime() <= t; i++) here[asc[i].direction === 'IN' ? 'add' : 'delete'](asc[i].person_id);
    samples.push({ t, n: here.size });
  };
  for (let t = first; t < now; t += step) upTo(t);
  upTo(now);

  const W = 800, H = 240, L = 32, R = 12, T = 12, B = 28;
  const max = Math.max(1, enrolled, ...samples.map((s) => s.n));
  const x = (t) => L + ((t - first) / (now - first)) * (W - L - R);
  const y = (v) => T + (1 - v / max) * (H - T - B);
  const line = samples.map((s, k) => `${k ? 'L' : 'M'}${x(s.t).toFixed(1)},${y(s.n).toFixed(1)}`).join(' ');
  const area = `${line} L${x(now).toFixed(1)},${y(0)} L${x(first).toFixed(1)},${y(0)} Z`;

  const grid = [...new Set([0, Math.round(max / 2), max])].map((v) => `
    <line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#F1EFEA"/>
    <text x="${L - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="#A8A29E">${v}</text>`).join('');

  const hourTicks = [];
  // Whole hours on the college's clocks, and not more labels than fit.
  const every = Math.ceil((now - first) / 3600000 / 12) * 3600000;
  for (let t = ui.fromField(ui.toField(first).slice(0, 13) + ':00').getTime() + 3600000; t < now; t += every) {
    hourTicks.push(`<text x="${x(t)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#A8A29E">${ui.time(t)}</text>`);
  }
  const marks = day?.working ? [day.start, day.end].filter((t) => t > first && t < now) : [];

  wrap.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" class="w-full h-auto block" id="occ-svg">
      <defs><linearGradient id="occ-fill" x1="0" x2="0" y1="0" y2="1">
        <stop offset="0" stop-color="#1F8A70" stop-opacity=".22"/><stop offset="1" stop-color="#1F8A70" stop-opacity="0"/>
      </linearGradient></defs>
      ${grid}${hourTicks.join('')}
      ${marks.map((t) => `<line x1="${x(t)}" x2="${x(t)}" y1="${T}" y2="${H - B}" stroke="#A8A29E" stroke-dasharray="3 3"/>`).join('')}
      <path d="${area}" fill="url(#occ-fill)"/>
      <path d="${line}" fill="none" stroke="#1F8A70" stroke-width="2" stroke-linejoin="round"/>
      <line id="occ-cursor" x1="0" x2="0" y1="${T}" y2="${H - B}" stroke="#1C1B19" stroke-opacity=".2" visibility="hidden"/>
      <circle id="occ-dot" r="4" fill="#fff" stroke="#1F8A70" stroke-width="2" visibility="hidden"/>
    </svg>
    <div id="occ-tip" class="chart-tip hidden"></div>`;

  const svg = wrap.querySelector('#occ-svg');
  const cursor = wrap.querySelector('#occ-cursor');
  const dot = wrap.querySelector('#occ-dot');
  const tip = wrap.querySelector('#occ-tip');
  svg.addEventListener('mousemove', (ev) => {
    const rect = svg.getBoundingClientRect();
    const sx = ((ev.clientX - rect.left) / rect.width) * W;
    let best = samples[0];
    for (const s of samples) if (Math.abs(x(s.t) - sx) < Math.abs(x(best.t) - sx)) best = s;
    const px = x(best.t), py = y(best.n);
    cursor.setAttribute('x1', px); cursor.setAttribute('x2', px); cursor.setAttribute('visibility', 'visible');
    dot.setAttribute('cx', px); dot.setAttribute('cy', py); dot.setAttribute('visibility', 'visible');
    tip.classList.remove('hidden');
    tip.style.left = `${20 + (px / W) * (rect.width)}px`;
    tip.style.top = `${20 + (py / H) * rect.height}px`;
    tip.innerHTML = `<span class="font-semibold">${best.n}</span> inside · ${ui.time(best.t)}`;
  });
  svg.addEventListener('mouseleave', () => {
    cursor.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); tip.classList.add('hidden');
  });
}
