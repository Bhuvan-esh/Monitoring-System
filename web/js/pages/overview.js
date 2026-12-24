// Overview: the landing page. One screen that answers "who is here, is it working, what happened today".
window.pages = window.pages || {};

pages.overview = {
  title: 'Overview',
  sub: 'Today at a glance for Room 101',
  actions: () => `
    <a href="#/movement" class="btn btn-secondary">${ui.icon('download')} Export report</a>
    <a href="#/live" class="btn btn-primary">${ui.icon('video')} Open live view</a>`,

  async render(view) {
    const [events, people, health, session, sightings, yesterday] = await Promise.all([
      api.events(), api.people(), api.health(), api.session(), api.sightings(), api.yesterday(),
    ]);

    const rows = ui.attendance(events, people);
    const enrolled = people.length;
    const present = rows.filter((r) => r.inside).length;
    const seen = rows.filter((r) => r.seen);
    const entries = events.filter((e) => e.direction === 'IN').length;
    const exits = events.length - entries;
    const start = new Date(session.starts_at).getTime();
    const inSession = ui.sessionSummary(session, events, people, sightings);
    const seenInSession = inSession.filter((r) => r.seen).length;
    const presentNow = inSession.filter((r) => rows.find((x) => x.p.id === r.p.id)?.inside).length;
    const uptime = Math.round((health.filter((h) => h.status === 'ok').length / health.length) * 100);
    const recognised = sightings.filter((s) => s.person_id).length;
    const recogRate = sightings.length ? Math.round((recognised / sightings.length) * 100) : 0;
    const unknownFaces = sightings.length - recognised;
    const nowLight = health[health.length - 1]?.light || 'BRIGHT';

    // session progress
    const end = new Date(session.ends_at).getTime();
    const progress = Math.max(0, Math.min(1, (Date.now() - start) / (end - start)));

    view.innerHTML = `
      <div class="space-y-6 fade-in">
        <div class="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          ${ui.kpi({ label: 'In the room now', value: present, unit: `/ ${enrolled}`, icon: 'users', hint: 'enrolled people' })}
          ${ui.kpi({ label: 'People seen today', value: seen.length, unit: `/ ${enrolled}`, icon: 'check',
            delta: ui.delta(seen.length - yesterday.people_seen, true), hint: 'vs yesterday' })}
          ${ui.kpi({ label: 'Entries & exits', value: entries + exits, icon: 'clock',
            hint: `${entries} entries · ${exits} exits today` })}
          ${ui.kpi({ label: 'Camera uptime', value: uptime, unit: '%', icon: 'activity',
            delta: ui.delta(uptime - yesterday.uptime_pct, true, ' pts'), hint: 'last 3 hours' })}
        </div>

        <div class="grid grid-cols-1 xl:grid-cols-3 gap-4">
          <div class="card xl:col-span-2">
            <div class="card-head">
              <div>
                <div class="card-title">Room occupancy</div>
                <div class="card-sub">People in the room through the day</div>
              </div>
              <div class="flex items-center gap-4 text-xs text-stone-500">
                <span class="flex items-center gap-1.5"><span class="h-2 w-2 rounded-full bg-brand-500"></span>In room</span>
                <span class="flex items-center gap-1.5"><span class="h-3 w-px bg-stone-400"></span>Lecture start</span>
              </div>
            </div>
            <div class="p-5 relative" id="chart-wrap"></div>
          </div>

          <div class="card flex flex-col">
            <div class="card-head">
              <div>
                <div class="card-title">Current lecture</div>
                <div class="card-sub">${ui.esc(session.group)} · ${ui.esc(session.room)}</div>
              </div>
              <span class="pill pill-green"><span class="dot"></span>Live</span>
            </div>
            <div class="p-5 flex-1 flex flex-col">
              <div class="text-lg font-semibold">${ui.esc(session.title)}</div>
              <div class="text-sm text-stone-500">${ui.esc(session.teacher)}</div>
              <div class="mt-4">
                <div class="flex justify-between text-xs text-stone-500 num">
                  <span>${ui.time(session.starts_at)}</span><span>${Math.round(progress * 100)}% done</span><span>${ui.time(session.ends_at)}</span>
                </div>
                <div class="mt-1.5 h-1.5 rounded-full bg-stone-100 overflow-hidden"><div class="h-full rounded-full bg-ink" style="width:${progress * 100}%"></div></div>
              </div>
              <div class="mt-6 flex items-center gap-5">
                ${donut(seenInSession, enrolled)}
                <div class="space-y-2 text-sm">
                  <div class="flex items-center gap-2"><span class="h-2 w-2 rounded-full bg-brand-500"></span><span class="text-stone-600">In room now</span><span class="ml-auto font-semibold num pl-6">${presentNow}</span></div>
                  <div class="flex items-center gap-2"><span class="h-2 w-2 rounded-full bg-brand-100"></span><span class="text-stone-600">Seen, then left</span><span class="ml-auto font-semibold num pl-6">${seenInSession - presentNow}</span></div>
                  <div class="flex items-center gap-2"><span class="h-2 w-2 rounded-full bg-stone-300"></span><span class="text-stone-600">Not seen</span><span class="ml-auto font-semibold num">${enrolled - seenInSession}</span></div>
                </div>
              </div>
              <a href="#/sessions" class="mt-auto pt-6 text-sm font-medium text-brand-600 hover:text-brand-700 inline-flex items-center gap-1">View all sessions ${ui.icon('external', 'h-3.5 w-3.5')}</a>
            </div>
          </div>
        </div>

        <div class="grid grid-cols-1 lg:grid-cols-3 gap-4">
          <div class="card">
            <div class="card-head"><div><div class="card-title">Arrivals</div><div class="card-sub">First entry of each person today</div></div></div>
            <ul class="divide-y divide-stone-100">
              ${rows.slice().sort((a, b) => (a.firstIn || 'z').localeCompare(b.firstIn || 'z')).map((r) => `
                <li class="px-5 py-3 flex items-center gap-3">
                  ${ui.avatar(r.p.name)}
                  <div class="min-w-0 flex-1">
                    <div class="text-sm font-medium truncate">${ui.esc(r.p.name)}</div>
                    <div class="text-xs text-stone-500">${r.firstIn ? 'Arrived ' + ui.time(r.firstIn) : 'No entry recorded'}</div>
                  </div>
                  ${ui.statusPill(r)}
                </li>`).join('')}
            </ul>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">Recent activity</div><div class="card-sub">Entries and exits detected by the camera</div></div></div>
            <ol class="px-5 py-4 space-y-4">
              ${events.slice(0, 8).map((e, i, arr) => `
                <li class="relative flex gap-3">
                  ${i < arr.length - 1 ? '<span class="absolute left-[15px] top-8 bottom-[-16px] w-px bg-stone-200"></span>' : ''}
                  <span class="h-8 w-8 shrink-0 rounded-full grid place-items-center ${e.direction === 'IN' ? 'bg-brand-50 text-brand-600' : 'bg-stone-100 text-stone-500'}">
                    ${ui.icon(e.direction === 'IN' ? 'arrowIn' : 'arrowOut', 'h-3.5 w-3.5')}</span>
                  <div class="min-w-0 pt-0.5">
                    <div class="text-sm"><span class="font-medium ${e.person_name ? '' : 'text-stone-500'}">${ui.esc(e.person_name || 'Unrecognised person')}</span>
                      <span class="text-stone-500">${e.direction === 'IN' ? 'entered' : 'left'}</span></div>
                    <div class="text-xs text-stone-400 num">${ui.time(e.ts)}</div>
                  </div>
                </li>`).join('')}
            </ol>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">System status</div><div class="card-sub">Camera and recognition quality</div></div></div>
            <dl class="divide-y divide-stone-100 text-sm">
              ${statusRow('Camera', '<span class="pill pill-green"><span class="dot"></span>Online</span>')}
              ${statusRow('Room light', ui.lightBadge(nowLight))}
              ${statusRow('Faces recognised', `<span class="font-semibold num">${recogRate}%</span>`)}
              ${statusRow('Unrecognised faces', `<span class="font-semibold num">${unknownFaces}</span>`)}
              ${statusRow('Video quality', '<span class="text-stone-600">1080p · 15 fps</span>')}
              ${statusRow('Data privacy', `<span class="inline-flex items-center gap-1 text-stone-600">${ui.icon('shield', 'h-3.5 w-3.5')} Consent on file</span>`)}
            </dl>
            <div class="px-5 py-4 border-t border-stone-100">
              <a href="#/health" class="text-sm font-medium text-brand-600 hover:text-brand-700 inline-flex items-center gap-1">Camera health details ${ui.icon('external', 'h-3.5 w-3.5')}</a>
            </div>
          </div>
        </div>
      </div>`;

    drawOccupancy(view.querySelector('#chart-wrap'), events, session, enrolled);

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
      <div><div class="text-xl font-semibold num">${Math.round(frac * 100)}%</div><div class="text-[10px] text-stone-400 -mt-0.5">seen</div></div>
    </div>
  </div>`;
}

// SVG area chart of people in the room, sampled every 5 minutes, with a hover tooltip.
function drawOccupancy(wrap, events, session, enrolled) {
  const asc = events.slice().sort((a, b) => a.ts.localeCompare(b.ts));
  const first = new Date(asc[0]?.ts || Date.now()).getTime() - 15 * 60000;
  const now = Date.now();
  const step = 5 * 60000;
  const samples = [];
  let n = 0, i = 0;
  for (let t = first; t <= now; t += step) {
    while (i < asc.length && new Date(asc[i].ts).getTime() <= t) { n += asc[i].direction === 'IN' ? 1 : -1; n = Math.max(0, n); i++; }
    samples.push({ t, n });
  }
  samples.push({ t: now, n: Math.max(0, asc.reduce((s, e) => s + (e.direction === 'IN' ? 1 : -1), 0)) });

  const W = 800, H = 240, L = 32, R = 12, T = 12, B = 28;
  const max = Math.max(enrolled, ...samples.map((s) => s.n));
  const x = (t) => L + ((t - first) / (now - first)) * (W - L - R);
  const y = (v) => T + (1 - v / max) * (H - T - B);
  const line = samples.map((s, k) => `${k ? 'L' : 'M'}${x(s.t).toFixed(1)},${y(s.n).toFixed(1)}`).join(' ');
  const area = `${line} L${x(now).toFixed(1)},${y(0)} L${x(first).toFixed(1)},${y(0)} Z`;

  const grid = [0, Math.round(max / 2), max].map((v) => `
    <line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" stroke="#F1EFEA"/>
    <text x="${L - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="#A8A29E">${v}</text>`).join('');

  const hourTicks = [];
  const h0 = new Date(first); h0.setMinutes(0, 0, 0);
  for (let t = h0.getTime() + 3600000; t < now; t += 3600000) {
    hourTicks.push(`<text x="${x(t)}" y="${H - 8}" text-anchor="middle" font-size="11" fill="#A8A29E">${ui.time(t)}</text>`);
  }
  const startX = x(new Date(session.starts_at).getTime());

  wrap.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" class="w-full h-auto block" id="occ-svg">
      <defs><linearGradient id="occ-fill" x1="0" x2="0" y1="0" y2="1">
        <stop offset="0" stop-color="#1F8A70" stop-opacity=".22"/><stop offset="1" stop-color="#1F8A70" stop-opacity="0"/>
      </linearGradient></defs>
      ${grid}${hourTicks.join('')}
      ${startX > L ? `<line x1="${startX}" x2="${startX}" y1="${T}" y2="${H - B}" stroke="#A8A29E" stroke-dasharray="3 3"/>` : ''}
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
    tip.innerHTML = `<span class="font-semibold">${best.n}</span> in room · ${ui.time(best.t)}`;
  });
  svg.addEventListener('mouseleave', () => {
    cursor.setAttribute('visibility', 'hidden'); dot.setAttribute('visibility', 'hidden'); tip.classList.add('hidden');
  });
}
