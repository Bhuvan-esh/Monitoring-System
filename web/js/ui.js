// Shared UI helpers used by all pages.
const ICONS = {
  grid: '<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
  video: '<path d="M23 7l-7 5 7 5V7z"/><rect x="1" y="5" width="15" height="14" rx="2"/>',
  list: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  users: '<path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>',
  scan: '<path d="M3 7V5a2 2 0 0 1 2-2h2M17 3h2a2 2 0 0 1 2 2v2M21 17v2a2 2 0 0 1-2 2h-2M7 21H5a2 2 0 0 1-2-2v-2"/><circle cx="12" cy="10" r="3"/><path d="M7 18a5 5 0 0 1 10 0"/>',
  activity: '<path d="M22 12h-4l-3 9L9 3l-3 9H2"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/>',
  download: '<path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4M7 10l5 5 5-5M12 15V3"/>',
  arrowIn: '<path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4M10 17l5-5-5-5M15 12H3"/>',
  arrowOut: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4M16 17l5-5-5-5M21 12H9"/>',
  clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
  check: '<path d="M20 6L9 17l-5-5"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  search: '<circle cx="11" cy="11" r="8"/><path d="M21 21l-4.35-4.35"/>',
  sun: '<circle cx="12" cy="12" r="5"/><path d="M12 1v2M12 21v2M4.22 4.22l1.42 1.42M18.36 18.36l1.42 1.42M1 12h2M21 12h2M4.22 19.78l1.42-1.42M18.36 5.64l1.42-1.42"/>',
  external: '<path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6M15 3h6v6M10 14L21 3"/>',
  bell: '<path d="M18 8a6 6 0 0 0-12 0c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/>',
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
};

const ui = {
  icon(name, cls = 'h-4 w-4') {
    return `<svg viewBox="0 0 24 24" class="${cls}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ''}</svg>`;
  },

  esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  },

  // ---------- time, always the college's, whatever this computer is set to ----------
  zone: 'Asia/Kolkata', // replaced by the college's setting after sign-in

  time(ts) {
    return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', timeZone: ui.zone });
  },
  date(ts, options = { day: 'numeric', month: 'short' }) {
    return new Date(ts).toLocaleDateString([], { ...options, timeZone: ui.zone });
  },
  // Date and time; the date is left out when it is today.
  when(ts) {
    return ui.dayOf(ts) === ui.dayOf(Date.now()) ? ui.time(ts) : `${ui.date(ts)}, ${ui.time(ts)}`;
  },
  // 2027-01-31, the college day of a moment
  dayOf(ts) {
    return new Date(ts).toLocaleDateString('en-CA', { timeZone: ui.zone });
  },
  // 2027-01-31T09:00, as a date-and-time field shows it
  toField(ts) {
    return new Date(ts).toLocaleString('sv-SE', { timeZone: ui.zone }).slice(0, 16).replace(' ', 'T');
  },
  // The moment at which the college's clocks show this date and time.
  fromField(text) {
    const wall = Date.parse(text + 'Z');
    const shown = (t) => Date.parse(new Date(t).toLocaleString('sv-SE', { timeZone: ui.zone }).replace(' ', 'T') + 'Z');
    let t = wall;
    for (let i = 0; i < 2; i++) t += wall - shown(t);
    return new Date(t);
  },
  // Working hours and breaks of one college day, or null when no schedule was entered.
  hours(schedule, day) {
    const usual = schedule.days.find((d) => d.day_of_week === (new Date(day + 'T00:00Z').getUTCDay() + 6) % 7);
    const special = schedule.special_days.find((d) => d.day === day);
    const today = special || usual;
    if (!today) return null;
    const at = (clock) => ui.fromField(`${day}T${clock.slice(0, 5)}`).getTime();
    return {
      working: today.is_working_day, note: special?.note || (special ? 'Special day' : ''),
      start: today.start && at(today.start), end: today.end && at(today.end),
      breaks: today.is_working_day ? (special && schedule.special_day_breaks === 'none' ? [] : usual?.breaks || []).map((b) => [at(b.start), at(b.end)]) : [],
    };
  },
  duration(ms) {
    const m = Math.max(0, Math.round(ms / 60000));
    return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
  },

  // ---------- keeping a page up to date ----------
  // Runs `load` now and then every few seconds while the page is open and visible, and calls `draw` when
  // something changed. Returns [first run, stop].
  live(load, draw, every = 4000) {
    let stopped = false, timer = null, before = null, latest = 0;
    const run = async (first) => {
      if (stopped) return;
      const mine = ++latest;                     // an older answer that arrives late must not replace a newer one
      try {
        if (first || !document.hidden) {
          const data = await load();
          ui.connection(true);
          const now = JSON.stringify(data);
          if (!stopped && mine === latest && now !== before) { before = now; draw(data, first); }
        }
      } catch (err) {
        if (first) throw err;
        ui.connection(err.status !== 0);
      }
      if (!stopped) { clearTimeout(timer); timer = setTimeout(run, every); }
    };
    return [run(true), () => { stopped = true; clearTimeout(timer); }, () => run(false)];
  },
  connection(ok) { document.getElementById('offline-pill').classList.toggle('hidden', ok); },

  initials(name) {
    if (!name) return '?';
    return name.replace(/^(Prof|Dr|Mr|Mrs|Ms)\.?\s+/i, '').split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
  },

  hue(name) {
    let h = 0;
    for (const c of name || '') h = (h * 31 + c.charCodeAt(0)) % 360;
    return h;
  },

  avatar(name, size = 'h-8 w-8 text-xs') {
    if (!name) {
      return `<span class="${size} shrink-0 inline-grid place-items-center rounded-full bg-stone-100 text-stone-400 font-medium border border-dashed border-stone-300">?</span>`;
    }
    const h = ui.hue(name);
    return `<span class="${size} shrink-0 inline-grid place-items-center rounded-full font-semibold"
      style="background:hsl(${h} 45% 93%);color:hsl(${h} 45% 32%)">${ui.esc(ui.initials(name))}</span>`;
  },

  // The face picture kept for a crossing, or initials when there is none or this user may not see it.
  crop(name, address) {
    const h = name ? ui.hue(name) : 30, sat = name ? 30 : 5;
    return `<div class="aspect-[4/3] rounded-lg grid place-items-center relative overflow-hidden"
      style="background:linear-gradient(180deg, hsl(${h} ${sat}% 92%), hsl(${h} ${sat}% 84%))">
      ${address ? `<img src="${ui.esc(address)}" alt="" loading="lazy" class="h-full w-full object-contain" />`
        : `<span class="text-lg font-semibold" style="color:hsl(${h} ${sat}% 40%)">${ui.esc(ui.initials(name))}</span>`}
    </div>`;
  },

  lightBadge(level) {
    const map = { BRIGHT: 'pill-amber', DIM: 'pill-blue', DARK: 'pill-indigo' };
    const text = { BRIGHT: 'Bright', DIM: 'Dim', DARK: 'Dark' };
    return level ? `<span class="pill ${map[level] || 'pill-gray'}">${text[level] || ui.esc(level)}</span>` : '<span class="text-stone-300">—</span>';
  },

  dirBadge(dir) {
    return dir === 'IN'
      ? `<span class="pill pill-green">${ui.icon('arrowIn', 'h-3 w-3')} Entry</span>`
      : `<span class="pill pill-gray">${ui.icon('arrowOut', 'h-3 w-3')} Exit</span>`;
  },

  // The six event types. An exit in restricted hours is something to look at, not misconduct, so it is not red.
  TYPES: {
    CHECK_IN: ['Check-in', 'pill-green', 'arrowIn'], CHECK_OUT: ['Check-out', 'pill-gray', 'arrowOut'],
    BREAK_EXIT: ['Break exit', 'pill-blue', 'arrowOut'], BREAK_RETURN: ['Break return', 'pill-blue', 'arrowIn'],
    RESTRICTED_EXIT: ['Restricted-hours exit', 'pill-amber', 'arrowOut'], AUTHORISED_EXIT: ['Authorised exit', 'pill-violet', 'arrowOut'],
  },
  typeBadge(e) {
    const [text, cls, icon] = ui.TYPES[e.event_type] || [];
    return text ? `<span class="pill ${cls}">${ui.icon(icon, 'h-3 w-3')} ${text}</span>` : ui.dirBadge(e.direction);
  },
  RESULTS: {
    matched: 'Recognised', low_confidence: 'Uncertain match', no_usable_face: 'Face not visible', not_registered: 'Not recognised',
  },
  reviewPill(status) {
    const [text, cls] = {
      auto: ['Recorded', 'pill-gray'], needs_review: ['Needs review', 'pill-amber'], confirmed: ['Confirmed', 'pill-green'],
      corrected: ['Corrected', 'pill-blue'], rejected: ['Rejected', 'pill-red'],
    }[status] || [status, 'pill-gray'];
    return `<span class="pill ${cls}">${ui.esc(text)}</span>`;
  },

  // Confidence as a short bar + number (reads better for non-technical viewers than a raw score).
  score(s) {
    if (s == null) return '<span class="text-stone-300">—</span>';
    const pct = Math.round(Math.min(1, s / 0.9) * 100);
    const c = s >= 0.6 ? '#1F8A70' : s >= 0.42 ? '#C58A1B' : '#A8A29E';
    return `<span class="inline-flex items-center gap-2">
      <span class="h-1.5 w-12 rounded-full bg-stone-100 overflow-hidden"><span class="block h-full rounded-full" style="width:${pct}%;background:${c}"></span></span>
      <span class="num text-xs text-stone-500">${Math.round(s * 100)}%</span></span>`;
  },

  delta(value, goodWhenUp = true, suffix = '') {
    if (value == null || Number.isNaN(value)) return '';
    if (value === 0) return '<span class="pill pill-gray">Same</span>';
    const up = value >= 0;
    const good = up === goodWhenUp;
    return `<span class="pill ${good ? 'pill-green' : 'pill-red'}">${up ? '▲' : '▼'} ${Math.abs(value)}${suffix}</span>`;
  },

  kpi({ label, value, unit = '', hint = '', delta = '', icon = '' }) {
    return `<div class="card p-5">
      <div class="flex items-center justify-between">
        <span class="kpi-label">${label}</span>
        ${icon ? `<span class="h-8 w-8 rounded-lg bg-canvas grid place-items-center text-stone-500">${ui.icon(icon)}</span>` : ''}
      </div>
      <div class="mt-3 flex items-baseline gap-1.5">
        <span class="kpi-value">${value}</span>${unit ? `<span class="text-sm text-stone-400">${unit}</span>` : ''}
      </div>
      <div class="mt-2 flex items-center gap-2 text-xs text-stone-500">${delta}${hint ? `<span>${hint}</span>` : ''}</div>
    </div>`;
  },

  // One row per person for one day. The state comes from the backend's sessions; nothing is worked out twice.
  // It records times only: no present, absent or late.
  attendance(events, sessions, people) {
    const valid = events.filter((e) => e.verification_status !== 'rejected');
    return people.filter((p) => p.active || valid.some((e) => e.person_id === p.id)).map((p) => {
      const evs = valid.filter((e) => e.person_id === p.id).sort((a, b) => a.ts.localeCompare(b.ts));
      const ins = evs.filter((e) => e.direction === 'IN');
      const outs = evs.filter((e) => e.direction === 'OUT');
      const last = sessions.filter((s) => s.person_id === p.id).sort((a, b) => a.check_in_at.localeCompare(b.check_in_at)).pop();
      return {
        p, entries: ins.length, exits: outs.length, firstIn: ins[0]?.ts, lastOut: outs[outs.length - 1]?.ts,
        state: last?.status || (evs.length ? 'closed' : 'none'), seen: evs.length > 0,
      };
    });
  },
  statusPill(r) {
    const [text, cls] = {
      open: ['<span class="dot"></span>Inside', 'pill-green'], on_break: ['On break', 'pill-blue'], closed: ['Outside', 'pill-gray'],
      needs_review: ['No exit recorded', 'pill-amber'], none: ['Not seen', 'pill-gray'],
    }[r.state];
    return `<span class="pill ${cls}">${text}</span>`;
  },

  // ---------- dialogs ----------
  // Shows `html` in a dialog. `ready(el, close)` connects its buttons. Anything with data-close closes it.
  dialog(title, html, ready = () => {}, wide = false) {
    const el = document.createElement('dialog');
    el.className = `sheet${wide ? ' wide' : ''}`;
    el.setAttribute('aria-label', title);
    el.innerHTML = `<div class="card-head sticky top-0 bg-white z-10"><div class="card-title">${ui.esc(title)}</div>
      <button type="button" data-close class="text-stone-400 hover:text-stone-700 px-1" aria-label="Close">✕</button></div>
      <div class="p-5">${html}</div>`;
    document.body.append(el);
    const close = () => el.close();
    el.addEventListener('close', () => el.remove());
    el.addEventListener('click', (e) => { if (e.target.closest('[data-close]')) close(); });
    ready(el, close);
    el.showModal();
    return close;
  },
  // Runs `work` once, with the button switched off meanwhile, and writes what went wrong into `out`.
  async attempt(button, out, work) {
    button.disabled = true;
    out.innerHTML = '';
    try { await work(); } catch (err) {
      out.innerHTML = `<span class="text-sm text-red-700">${ui.esc(err.message)}</span>`;
    } finally { button.disabled = false; }
  },
  confirm(title, text, action, work, danger = false) {
    ui.dialog(title, `<p class="text-sm text-stone-600">${text}</p><div id="c-msg" class="mt-3"></div>
      <div class="mt-5 flex justify-end gap-2"><button type="button" data-close class="btn btn-secondary">Cancel</button>
      <button type="button" id="c-yes" class="btn ${danger ? 'btn-danger' : 'btn-primary'}">${ui.esc(action)}</button></div>`, (el, close) => {
      const yes = el.querySelector('#c-yes');
      yes.addEventListener('click', () => ui.attempt(yes, el.querySelector('#c-msg'), async () => { await work(); close(); }));
    });
  },
  // A segmented control: [[value, text], ...]
  seg(id, options, chosen) {
    return `<div class="seg" id="${id}">${options.map(([v, t]) =>
      `<button type="button" data-v="${ui.esc(v)}" class="${v === chosen ? 'active' : ''}">${ui.esc(t)}</button>`).join('')}</div>`;
  },
  onSeg(root, id, changed) {
    const buttons = root.querySelectorAll(`#${id} button`);
    buttons.forEach((b) => b.addEventListener('click', () => {
      buttons.forEach((x) => x.classList.toggle('active', x === b));
      changed(b.dataset.v);
    }));
  },
  download(name, rows) {
    // A cell that starts like a formula would be run by Excel.
    const cell = (v) => `"${String(v ?? '').replace(/^(?=[=+\-@\t\r])/, "'").replace(/"/g, '""')}"`;
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob(['\ufeff' + rows.map((r) => r.map(cell).join(',')).join('\r\n')], { type: 'text/csv' }));
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },

  empty(msg) {
    return `<div class="py-12 text-center text-sm text-stone-400">${msg}</div>`;
  },
};
