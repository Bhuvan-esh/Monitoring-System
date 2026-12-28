// Settings: the timetable, user accounts, and the values from config/settings.yaml (PRD P7: nothing hard-coded).
window.pages = window.pages || {};

pages.settings = {
  title: 'Settings',
  sub: 'Working hours, accounts, and how the system detects, recognises and records people',

  async render(view) {
    const s = await api.settings();
    const groups = {
      movement: ['Entry & exit', 'When a movement counts as someone coming in or going out'],
      faces: ['Face recognition', 'Quality checks and how sure a match must be'],
      detect: ['People detection', 'Finding people in the picture'],
      track: ['Following people', 'Keeping hold of a person from one picture to the next'],
      light: ['Lighting', 'Brightness levels that switch between bright, dim and dark'],
      capture: ['Video capture', 'How often frames are analysed'],
      retention: ['Keeping pictures', 'Days until pictures of a crossing are deleted'],
    };
    const value = (k, v) => k === 'door_line' ? (v ? 'drawn' : 'not drawn') : v === null ? 'not decided' : v;
    view.innerHTML = `
      <div class="space-y-4 fade-in">
        <div id="schedule"></div>
        ${api.can('admin') ? '<div id="accounts"></div><div id="backups"></div>' : ''}
        <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
          ${Object.entries(groups).map(([key, [title, sub]]) => `
          <div class="card self-start">
            <div class="card-head"><div><div class="card-title">${title}</div><div class="card-sub">${sub}</div></div>
              ${key === 'movement' ? '<a href="#/live" class="text-sm font-medium text-brand-600 hover:text-brand-700">Gate line →</a>' : ''}</div>
            <dl class="divide-y divide-stone-100 text-sm">
              ${Object.entries(s[key] || {}).map(([k, v]) => `
                <div class="px-5 py-3 flex items-center justify-between gap-4">
                  <dt class="text-stone-600">${ui.esc(k.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase()))}</dt>
                  <dd class="font-mono text-xs bg-canvas border border-line rounded-md px-2 py-1">${ui.esc(value(k, v))}</dd>
                </div>`).join('')}
            </dl>
          </div>`).join('')}
        </div>
        <div class="card p-5 flex items-start gap-3 text-sm text-stone-600">
          <span class="text-brand-600 mt-0.5">${ui.icon('shield')}</span>
          <div>Camera address and passwords are stored only on the server and are never shown in the dashboard.
          The values in these cards come from <span class="font-mono text-xs">config/settings.yaml</span>.</div>
        </div>
      </div>`;
    await Promise.all([
      drawSchedule(view.querySelector('#schedule')),
      api.can('admin') && drawAccounts(view.querySelector('#accounts')),
      api.can('admin') && drawBackups(view.querySelector('#backups')),
    ]);
  },
};
