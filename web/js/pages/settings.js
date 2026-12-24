// Settings – read-only view of config/settings.yaml (PRD P7: nothing hard-coded).
window.pages = window.pages || {};

pages.settings = {
  title: 'Settings',
  sub: 'How the system detects, recognises and records people',

  async render(view) {
    const s = await api.settings();
    const groups = {
      movement: ['Entry & exit', 'When a movement counts as someone coming in or going out'],
      faces: ['Face recognition', 'Quality checks and how sure a match must be'],
      detect: ['People detection', 'Finding people in the picture'],
      light: ['Lighting', 'Brightness levels that switch between bright, dim and dark'],
      capture: ['Video capture', 'How often frames are analysed'],
    };
    view.innerHTML = `
      <div class="grid grid-cols-1 lg:grid-cols-2 gap-4 fade-in">
        ${Object.entries(groups).map(([key, [title, sub]]) => `
          <div class="card">
            <div class="card-head"><div><div class="card-title">${title}</div><div class="card-sub">${sub}</div></div></div>
            <dl class="divide-y divide-stone-100 text-sm">
              ${Object.entries(s[key] || {}).map(([k, v]) => `
                <div class="px-5 py-3 flex items-center justify-between gap-4">
                  <dt class="text-stone-600">${ui.esc(k.replace(/_/g, ' ').replace(/^\w/, (c) => c.toUpperCase()))}</dt>
                  <dd class="font-mono text-xs bg-canvas border border-line rounded-md px-2 py-1">${ui.esc(v)}</dd>
                </div>`).join('')}
            </dl>
          </div>`).join('')}
        <div class="card p-5 lg:col-span-2 flex items-start gap-3 text-sm text-stone-600">
          <span class="text-brand-600 mt-0.5">${ui.icon('shield')}</span>
          <div>Camera address and passwords are stored only on the server and are never shown in the dashboard.
          Values above come from <span class="font-mono text-xs">config/settings.yaml</span>.</div>
        </div>
      </div>`;
  },
};
