// Recognition – best face crop per track per window, with match confidence (stages 7–10).
window.pages = window.pages || {};

pages.sightings = {
  title: 'Recognition',
  sub: 'Faces the camera captured today and who they matched',

  async render(view) {
    const sightings = await api.sightings();
    const known = sightings.filter((s) => s.person_id).length;

    view.innerHTML = `
      <div class="space-y-5 fade-in">
        <div class="grid grid-cols-1 sm:grid-cols-3 gap-4">
          ${ui.kpi({ label: 'Faces captured', value: sightings.length, icon: 'scan', hint: 'today' })}
          ${ui.kpi({ label: 'Recognised', value: sightings.length ? Math.round((known / sightings.length) * 100) : 0, unit: '%', icon: 'check', hint: `${known} matched to a person` })}
          ${ui.kpi({ label: 'Unrecognised', value: sightings.length - known, icon: 'users', hint: 'visitors or not enrolled' })}
        </div>

        <div class="flex flex-wrap items-center gap-3">
          <div class="seg" id="f-who">
            <button class="active" data-v="">All</button>
            <button data-v="known">Recognised</button>
            <button data-v="unknown">Unrecognised</button>
          </div>
          <div class="seg" id="f-light">
            <button class="active" data-v="">Any lighting</button>
            <button data-v="BRIGHT">Bright</button>
            <button data-v="DIM">Dim</button>
          </div>
        </div>
        <div id="grid" class="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 2xl:grid-cols-5 gap-4"></div>
      </div>`;

    const f = { who: '', light: '' };
    const grid = view.querySelector('#grid');
    const draw = () => {
      const rows = sightings.filter((s) =>
        (!f.who || (f.who === 'known' ? s.person_id : !s.person_id)) && (!f.light || s.light === f.light));
      grid.innerHTML = rows.map((s) => `
        <div class="card p-3 space-y-3">
          ${ui.crop(s.person_name, s.light)}
          <div class="px-1">
            <div class="flex items-center justify-between gap-2">
              <span class="truncate text-sm font-medium ${s.person_name ? '' : 'text-stone-500'}">${ui.esc(s.person_name || 'Unrecognised')}</span>
              ${ui.lightBadge(s.light)}
            </div>
            <div class="mt-2 flex items-center justify-between">
              ${ui.score(s.score)}
              <span class="text-xs text-stone-400 num">${ui.time(s.ts)}</span>
            </div>
          </div>
        </div>`).join('') || `<div class="col-span-full">${ui.empty('No faces match these filters')}</div>`;
    };
    ['who', 'light'].forEach((k) => view.querySelectorAll(`#f-${k} button`).forEach((b) => b.addEventListener('click', () => {
      f[k] = b.dataset.v;
      view.querySelectorAll(`#f-${k} button`).forEach((x) => x.classList.toggle('active', x === b));
      draw();
    })));
    draw();
  },
};
