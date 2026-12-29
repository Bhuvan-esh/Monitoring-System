// Unrecognised faces – people seen at the gate who are not registered. They count for no faculty member.
window.pages = window.pages || {};

pages.unrecognised = {
  title: 'Unrecognised faces',
  sub: 'People at the gate who are not registered',
  actions: () => `<input id="u-day" type="date" class="input !w-40" aria-label="Day" />`,

  async render(view, actions) {
    const today = ui.dayOf(Date.now());
    const day = actions.querySelector('#u-day');
    day.value = day.max = today;
    const f = { dir: '' };
    const { retention } = await api.settings();
    const [first, stop, refresh] = ui.live(() => api.unrecognised(day.value || today),
      (faces, isFirst) => pages.unrecognised.draw(view, faces, isFirst, f, refresh, retention.unrecognised_images_days));
    day.addEventListener('change', () => refresh());
    await first;
    return stop;
  },

  draw(view, faces, isFirst, f, refresh, days) {
    const entries = faces.filter((s) => s.direction === 'IN').length;
    view.innerHTML = `
      <div class="space-y-5 ${isFirst ? 'fade-in' : ''}">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          ${ui.kpi({ label: 'Unrecognised faces', value: faces.length, icon: 'users', hint: 'one for each crossing, not each person' })}
          ${ui.kpi({ label: 'Came in', value: entries, icon: 'scan', hint: 'not counted as faculty' })}
          ${ui.kpi({ label: 'Went out', value: faces.length - entries, icon: 'scan', hint: 'not counted as faculty' })}
        </div>
        ${ui.seg('u-dir', [['', 'All'], ['IN', 'Came in'], ['OUT', 'Went out']], f.dir)}
        <div id="u-grid" class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-5 gap-4"></div>
        <p class="text-xs text-stone-500">${days == null ? 'Face pictures are kept until the college decides for how long.' : `Face pictures are deleted after ${days} day${days === 1 ? '' : 's'}; the time and direction stay.`}
          ${api.can('approver') ? '' : 'Pictures of unrecognised people are shown to approvers only.'}</p>
      </div>`;

    const grid = view.querySelector('#u-grid');
    const draw = () => {
      const rows = faces.filter((s) => !f.dir || s.direction === f.dir);
      grid.innerHTML = rows.map((s) => `
        <div class="card p-3 space-y-3">
          ${ui.crop(null, s.face)}
          <div class="px-1">
            <div class="flex items-center justify-between gap-2">
              <span class="truncate text-sm font-medium text-stone-500">Not recognised</span>
              <span class="text-xs text-stone-400 num">${ui.time(s.ts)}</span>
            </div>
            <div class="mt-2 flex items-center justify-between gap-2">${ui.dirBadge(s.direction)}
              ${api.can('approver') ? `<button type="button" class="text-xs font-medium text-brand-600 hover:text-brand-700" data-review="${s.event_id}">Details</button>` : ui.lightBadge(s.light)}</div>
          </div>
        </div>`).join('') || `<div class="col-span-full">${ui.empty(faces.length ? 'No faces match this filter' : 'No unrecognised faces on this day')}</div>`;
      grid.querySelectorAll('[data-review]').forEach((b) => b.addEventListener('click', () => openReview(+b.dataset.review, refresh)));
    };
    ui.onSeg(view, 'u-dir', (v) => { f.dir = v; draw(); });
    draw();
  },
};
