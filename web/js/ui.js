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
  shield: '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
};

const ui = {
  icon(name, cls = 'h-4 w-4') {
    return `<svg viewBox="0 0 24 24" class="${cls}" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ''}</svg>`;
  },

  esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
  },

  time(ts) {
    return new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  },

  initials(name) {
    if (!name) return '?';
    return name.replace(/^Prof\.\s*/, '').split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase();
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

  // Placeholder for a face crop until real crops come from data/crops/.
  crop(name, light) {
    const h = name ? ui.hue(name) : 30;
    const s = name ? 30 : 5;
    const dim = light === 'DIM' ? 0.82 : 1;
    return `<div class="aspect-[4/3] rounded-lg grid place-items-center relative overflow-hidden"
      style="background:linear-gradient(180deg, hsl(${h} ${s}% ${92 * dim}%), hsl(${h} ${s}% ${84 * dim}%))">
      <div class="absolute bottom-0 w-1/2 h-[38%] rounded-t-full" style="background:hsl(${h} ${s}% ${72 * dim}%)"></div>
      <div class="absolute top-[22%] h-[30%] aspect-square rounded-full" style="background:hsl(${h} ${s}% ${76 * dim}%)"></div>
      <span class="absolute top-2 left-2 text-[10px] font-medium px-1.5 py-0.5 rounded bg-white/80 text-stone-600">${ui.esc(ui.initials(name))}</span>
    </div>`;
  },

  lightBadge(level) {
    const map = { BRIGHT: 'pill-amber', DIM: 'pill-blue', DARK: 'pill-indigo' };
    const text = { BRIGHT: 'Bright', DIM: 'Dim', DARK: 'Dark' };
    return `<span class="pill ${map[level] || 'pill-gray'}">${text[level] || level}</span>`;
  },

  dirBadge(dir) {
    return dir === 'IN'
      ? `<span class="pill pill-green">${ui.icon('arrowIn', 'h-3 w-3')} Entry</span>`
      : `<span class="pill pill-gray">${ui.icon('arrowOut', 'h-3 w-3')} Exit</span>`;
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
    if (value == null) return '';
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

  // Per-person entry/exit summary for today, used by Overview and Attendance log.
  // Only records times (architecture §12): no present/absent or late rules.
  attendance(events, people) {
    return people.map((p) => {
      const evs = events.filter((e) => e.person_id === p.id).sort((a, b) => a.ts.localeCompare(b.ts));
      const ins = evs.filter((e) => e.direction === 'IN');
      const outs = evs.filter((e) => e.direction === 'OUT');
      const last = evs[evs.length - 1];
      return {
        p, entries: ins.length, firstIn: ins[0]?.ts, lastOut: outs[outs.length - 1]?.ts,
        inside: last ? last.direction === 'IN' : false,
        seen: evs.length > 0,
      };
    });
  },

  // Time ranges a person was in the room, built from their IN/OUT events.
  intervals(events, personId) {
    const evs = events.filter((e) => e.person_id === personId).sort((a, b) => a.ts.localeCompare(b.ts));
    const out = [];
    let open = null;
    for (const e of evs) {
      const t = new Date(e.ts).getTime();
      if (e.direction === 'IN' && open == null) open = t;
      if (e.direction === 'OUT' && open != null) { out.push([open, t]); open = null; }
    }
    if (open != null) out.push([open, Date.now()]);
    return out;
  },

  // For one session: when each person was in the room during it, plus the evidence behind it.
  sessionSummary(session, events, people, sightings) {
    const s0 = new Date(session.starts_at).getTime();
    const s1 = Math.min(new Date(session.ends_at).getTime(), Date.now());
    const inWin = (ts) => { const t = new Date(ts).getTime(); return t >= s0 && t <= s1; };
    return people.map((p) => {
      const parts = ui.intervals(events, p.id)
        .map(([a, b]) => [Math.max(a, s0), Math.min(b, s1)])
        .filter(([a, b]) => b > a);
      const minutes = Math.round(parts.reduce((m, [a, b]) => m + (b - a), 0) / 60000);
      const evs = events.filter((e) => e.person_id === p.id && inWin(e.ts));
      const sig = sightings.filter((x) => x.person_id === p.id && inWin(x.ts));
      const best = sig.reduce((b, x) => (!b || x.score > b.score ? x : b), null);
      return {
        p, minutes, parts, events: evs, sightings: sig, best,
        firstIn: parts[0]?.[0], lastOut: parts.length ? parts[parts.length - 1][1] : null,
        seen: parts.length > 0,
      };
    });
  },

  statusPill(r) {
    if (!r.seen) return '<span class="pill pill-gray">Not seen</span>';
    return r.inside
      ? '<span class="pill pill-green"><span class="dot"></span>In room</span>'
      : '<span class="pill pill-gray">Left</span>';
  },

  empty(msg) {
    return `<div class="py-12 text-center text-sm text-stone-400">${msg}</div>`;
  },
};
