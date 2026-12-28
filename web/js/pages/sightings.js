// Recognition – what the face check found at each crossing, with the match score.
window.pages = window.pages || {};

pages.sightings = {
  title: 'Recognition',
  sub: 'Faces seen at the gate and who they matched',
  actions: () => `<input id="s-day" type="date" class="input !w-40" aria-label="Day" />`,

  async render(view, actions) {
    const today = ui.dayOf(Date.now());
    const day = actions.querySelector('#s-day');
    day.value = day.max = today;
    const f = { who: '', light: '' };
    const [first, stop, refresh] = ui.live(async () => {
      const [sightings, stats] = await Promise.all([api.sightings(day.value || today), api.today()]);
      return { sightings, strangers: (day.value || today) === today ? stats.not_registered : null };
    }, (data, isFirst) => pages.sightings.draw(view, data, isFirst, f, refresh));
    day.addEventListener('change', () => refresh());
    await first;
    return stop;
  },

  draw(view, { sightings, strangers }, isFirst, f, refresh) {
    const known = sightings.filter((s) => s.person_id).length;

    view.innerHTML = `
      <div class="space-y-5 ${isFirst ? 'fade-in' : ''}">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          ${ui.kpi({ label: 'Crossings checked', value: sightings.length, icon: 'scan', hint: strangers == null ? '' : `and ${strangers} by people who are not registered` })}
          ${ui.kpi({ label: 'Recognised', value: sightings.length ? Math.round((known / sightings.length) * 100) : '—', unit: sightings.length ? '%' : '', icon: 'check', hint: `${known} matched to a person` })}
          ${ui.kpi({ label: 'Not identified', value: sightings.length - known, icon: 'users', hint: 'uncertain, or no face visible' })}
        </div>

        <div class="flex flex-wrap items-center gap-3">
          ${ui.seg('f-who', [['', 'All'], ['known', 'Recognised'], ['unknown', 'Not identified']], f.who)}
          ${ui.seg('f-light', [['', 'Any lighting'], ['BRIGHT', 'Bright'], ['DIM', 'Dim'], ['DARK', 'Dark']], f.light)}
        </div>
        <div id="grid" class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-5 gap-4"></div>
      </div>`;

    const grid = view.querySelector('#grid');
    const draw = () => {
      const rows = sightings.filter((s) =>
        (!f.who || (f.who === 'known' ? s.person_id : !s.person_id)) && (!f.light || s.light === f.light));
      grid.innerHTML = rows.map((s) => `
        <div class="card p-3 space-y-3">
          ${ui.crop(s.person_name, s.face)}
          <div class="px-1">
            <div class="flex items-center justify-between gap-2">
              <span class="truncate text-sm font-medium ${s.person_name ? '' : 'text-stone-500'}">${ui.esc(s.person_name || ui.RESULTS[s.identity_result])}</span>
              ${ui.lightBadge(s.light)}
            </div>
            <div class="mt-2 flex items-center justify-between">
              ${ui.score(s.score)}
              <span class="text-xs text-stone-400 num">${ui.time(s.ts)}</span>
            </div>
            <div class="mt-2 flex items-center justify-between gap-2">${ui.dirBadge(s.direction)}
              ${api.can('approver') ? `<button type="button" class="text-xs font-medium text-brand-600 hover:text-brand-700" data-review="${s.event_id}">${s.verification_status === 'needs_review' ? 'Review' : 'Details'}</button>` : ui.reviewPill(s.verification_status)}</div>
          </div>
        </div>`).join('') || `<div class="col-span-full">${ui.empty(sightings.length ? 'No faces match these filters' : 'No crossings on this day')}</div>`;
      grid.querySelectorAll('[data-review]').forEach((b) => b.addEventListener('click', () => {
        const s = sightings.find((x) => x.event_id === +b.dataset.review);
        openReview(s.event_id, s.ts, refresh);
      }));
    };
    ['who', 'light'].forEach((k) => ui.onSeg(view, `f-${k}`, (v) => { f[k] = v; draw(); }));
    draw();
  },
};
