// Settings, part 1: working hours, breaks and special days. Everybody can read them, administrators change them.
const DAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

async function drawSchedule(box) {
  let saved = await api.schedule();
  const admin = api.can('admin');
  const off = admin ? '' : 'disabled';
  const short = (t) => (t || '').slice(0, 5);
  // What is on the screen, saved as a whole.
  let days, special, changed;
  const reset = () => {
    days = DAYS.map((_, i) => {
      const d = saved.days.find((x) => x.day_of_week === i);
      return { on: !!d?.is_working_day, start: short(d?.start), end: short(d?.end), breaks: (d?.breaks || []).map((b) => ({ start: short(b.start), end: short(b.end) })) };
    });
    special = saved.special_days.map((d) => ({ day: d.day, on: d.is_working_day, start: short(d.start), end: short(d.end), note: d.note || '' }));
    changed = false;
  };
  reset();
  const time = (path, value, label, enabled = true) =>
    `<input type="time" data-path="${path}" value="${value}" aria-label="${label}" class="input !w-32 !py-1.5" ${off} ${enabled ? '' : 'disabled'} />`;
  const cross = (action, label) => admin ? `<button type="button" data-do="${action}" class="text-stone-400 hover:text-stone-700 px-1" aria-label="${label}">✕</button>` : '';

  const draw = () => {
    box.innerHTML = `
      <form class="card overflow-hidden">
        <div class="card-head flex-wrap">
          <div><div class="card-title">Working hours and breaks</div>
            <div class="card-sub">College time (${ui.esc(saved.timezone)}). They decide which exits are breaks and which are in restricted hours.</div></div>
          ${saved.configured ? '' : '<span class="pill pill-amber">Not entered yet</span>'}
        </div>
        <div class="table-wrap"><table class="data">
          <thead><tr><th>Day</th><th>Working day</th><th>From</th><th>Until</th><th>Breaks</th></tr></thead>
          <tbody>${days.map((d, i) => `
            <tr><td class="font-medium text-ink">${DAYS[i]}</td>
              <td><input type="checkbox" data-path="days.${i}.on" ${d.on ? 'checked' : ''} ${off} aria-label="${DAYS[i]} is a working day" class="accent-[#1F8A70]" /></td>
              <td>${time(`days.${i}.start`, d.start, `${DAYS[i]} from`, d.on)}</td><td>${time(`days.${i}.end`, d.end, `${DAYS[i]} until`, d.on)}</td>
              <td><div class="flex flex-wrap items-center gap-x-4 gap-y-2">
                ${d.on ? d.breaks.map((b, j) => `<span class="flex items-center gap-1.5">${time(`days.${i}.breaks.${j}.start`, b.start, 'Break from')}–${time(`days.${i}.breaks.${j}.end`, b.end, 'Break until')}${cross(`unbreak.${i}.${j}`, 'Remove this break')}</span>`).join('') : ''}
                ${admin && d.on ? `<button type="button" data-do="break.${i}" class="text-brand-600 font-medium text-xs">+ Break</button>` : !d.on || d.breaks.length ? '' : '<span class="text-stone-300">none</span>'}
              </div></td></tr>`).join('')}
          </tbody></table></div>
        <div class="px-5 py-4 border-t border-stone-100">
          <div class="flex items-center justify-between gap-3">
            <div><div class="text-sm font-medium">Special days</div>
              <div class="text-xs text-stone-500">Holidays and days with other hours. On a special working day ${saved.special_day_breaks === 'none' ? 'there are no breaks' : 'the usual breaks of that weekday apply'}.</div></div>
            ${admin ? '<div class="flex gap-2"><button type="button" data-do="copy" class="btn btn-secondary btn-small">Copy Monday to all working days</button><button type="button" data-do="special" class="btn btn-secondary btn-small">Add special day</button></div>' : ''}
          </div>
          <div class="mt-3 space-y-2 text-sm">
            ${special.map((d, i) => `<div class="flex flex-wrap items-center gap-2">
              <input type="date" data-path="special.${i}.day" value="${d.day}" required aria-label="Special day" class="input !w-40 !py-1.5" ${off} />
              <label class="flex items-center gap-1.5"><input type="checkbox" data-path="special.${i}.on" ${d.on ? 'checked' : ''} ${off} class="accent-[#1F8A70]" />Working day</label>
              ${d.on ? `${time(`special.${i}.start`, d.start, 'From')}–${time(`special.${i}.end`, d.end, 'Until')}` : ''}
              <input data-path="special.${i}.note" value="${ui.esc(d.note)}" maxlength="200" placeholder="Name, e.g. Republic Day" aria-label="Name" class="input !w-56 !py-1.5" ${off} />
              ${cross(`unspecial.${i}`, 'Remove this special day')}</div>`).join('') || '<div class="text-xs text-stone-400">None entered</div>'}
          </div>
        </div>
        ${admin ? `<div class="px-5 py-3 border-t border-stone-100 flex items-center justify-end gap-3">
          <div id="sc-msg" class="mr-auto text-sm"></div>
          <button type="button" data-do="reset" class="btn btn-secondary" ${changed ? '' : 'disabled'}>Undo</button>
          <button type="submit" class="btn btn-primary" ${changed ? '' : 'disabled'}>Save timetable</button></div>` : ''}
      </form>`;
  };
  draw();
  if (!admin) return;

  box.addEventListener('input', (ev) => {
    const path = ev.target.dataset.path?.split('.');
    if (!path) return;
    const key = path.pop();
    const target = path.reduce((o, k) => o[k], { days, special });
    target[key] = ev.target.type === 'checkbox' ? ev.target.checked : ev.target.value;
    changed = true;
    if (key === 'on') draw();
    else box.querySelectorAll('[type=submit], [data-do=reset]').forEach((b) => { b.disabled = false; });
  });
  box.addEventListener('click', (ev) => {
    const [what, i, j] = ev.target.closest('[data-do]')?.dataset.do.split('.') || [];
    if (!what) return;
    if (what === 'reset') { reset(); draw(); return; }
    if (what === 'break') days[i].breaks.push({ start: '', end: '' });
    if (what === 'unbreak') days[i].breaks.splice(j, 1);
    if (what === 'special') special.push({ day: '', on: false, start: '', end: '', note: '' });
    if (what === 'unspecial') special.splice(i, 1);
    if (what === 'copy') days.forEach((d) => { if (d.on) Object.assign(d, { start: days[0].start, end: days[0].end, breaks: days[0].breaks.map((b) => ({ ...b })) }); });
    changed = true;
    draw();
  });
  box.addEventListener('submit', (ev) => {
    ev.preventDefault();
    const msg = box.querySelector('#sc-msg');
    ui.attempt(ev.submitter || box.querySelector('[type=submit]'), msg, async () => {
      const hours = (d, name) => {
        if (d.on && (!d.start || !d.end || d.end <= d.start)) throw new Error(`${name}: enter a start and a later end.`);
        return { is_working_day: d.on, start: d.on ? d.start : null, end: d.on ? d.end : null };
      };
      saved = await api.saveSchedule(days.map((d, i) => {
        const h = hours(d, DAYS[i]);
        if (d.on && d.breaks.some((b) => !b.start || !b.end || b.end <= b.start || b.start < d.start || b.end > d.end)) throw new Error(`${DAYS[i]}: a break needs a start and a later end, inside working hours.`);
        return { ...h, day_of_week: i, breaks: d.on ? d.breaks : [] };
      }), special.map((d) => ({ ...hours(d, d.note || d.day), day: d.day, note: d.note.trim() || null })));
      reset();
      draw();
      box.querySelector('#sc-msg').innerHTML = '<span class="text-brand-700">Saved. It applies to crossings from now on.</span>';
    });
  });
}
