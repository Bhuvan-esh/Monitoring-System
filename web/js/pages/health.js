// Camera health – per-minute OK / fault / dark timeline (architecture §3 stage 1, §5).
window.pages = window.pages || {};

pages.health = {
  title: 'Camera health',
  sub: 'Minute-by-minute status for the last 3 hours',

  async render(view) {
    const [first, stop] = ui.live(async () => {
      const [health, camera] = await Promise.all([api.health(), api.camera()]);
      return { health, camera };
    }, (data, isFirst) => pages.health.draw(view, data, isFirst), 10000);
    await first;
    return stop;
  },

  draw(view, { health, camera }, isFirst) {
    const count = (s) => health.filter((h) => h.status === s).length;
    const ok = count('ok'), fault = count('fault'), dark = count('dark');
    const total = health.length - count('none'); // minutes with a report
    const frames = health.reduce((n, h) => n + h.frames_ok, 0);
    const color = { ok: 'bg-brand-500', fault: 'bg-red-500', dark: 'bg-indigo-400', none: 'bg-stone-200' };
    const lightColor = { BRIGHT: 'bg-amber-300', DIM: 'bg-sky-300', DARK: 'bg-indigo-400' };

    const cells = (key, palette) => health.map((h) =>
      `<div class="health-cell flex-1 ${palette[h[key]] || 'bg-stone-200'} hover:opacity-70" title="${ui.time(h.ts)} · ${h.status === 'none' ? 'no report' : `${h.status.toUpperCase()} · ${h.light || 'light unknown'} · ${(h.frames_ok / 60).toFixed(1)} pictures per second${h.frames_bad ? ` · ${h.frames_bad} bad` : ''}`}"></div>`).join('');
    const marks = health.filter((_, i) => i % 30 === 0).map((h) => `<span class="num">${ui.time(h.ts)}</span>`).join('');
    const legend = (items) => `<div class="flex gap-4 text-xs text-stone-500">${items.map(([c, l]) =>
      `<span class="flex items-center gap-1.5"><span class="h-2.5 w-2.5 rounded-sm ${c}"></span>${l}</span>`).join('')}</div>`;

    view.innerHTML = `
      <div class="space-y-6 ${isFirst ? 'fade-in' : ''}">
        <div class="grid grid-cols-2 lg:grid-cols-4 gap-4">
          ${ui.kpi({ label: 'Uptime', value: total ? Math.round((ok / total) * 100) : '—', unit: total ? '%' : '', icon: 'activity', hint: total ? `${ok} of ${total} reported minutes` : 'no reports in this time' })}
          ${ui.kpi({ label: 'Stream faults', value: fault, unit: 'min', icon: 'video', hint: 'video dropped' })}
          ${ui.kpi({ label: 'Too dark', value: dark, unit: 'min', icon: 'sun', hint: 'faces not trusted' })}
          ${ui.kpi({ label: 'Lighting now', value: ui.lightBadge(camera?.light), icon: 'sun', hint: 'measured from the video' })}
        </div>

        <div class="card">
          <div class="card-head"><div><div class="card-title">Timeline</div><div class="card-sub">Hover a bar for that minute. Grey minutes have no report, for example because the camera was switched off.</div></div></div>
          <div class="p-5 space-y-6">
            <div>
              <div class="flex items-center justify-between mb-2"><span class="text-sm font-medium">Video stream</span>
                ${legend([['bg-brand-500', 'OK'], ['bg-red-500', 'Fault'], ['bg-indigo-400', 'Too dark'], ['bg-stone-200', 'No report']])}</div>
              <div class="flex gap-px">${cells('status', color)}</div>
            </div>
            <div>
              <div class="flex items-center justify-between mb-2"><span class="text-sm font-medium">Light at the gate</span>
                ${legend([['bg-amber-300', 'Bright'], ['bg-sky-300', 'Dim'], ['bg-indigo-400', 'Dark']])}</div>
              <div class="flex gap-px">${cells('light', lightColor)}</div>
            </div>
            <div class="flex justify-between text-xs text-stone-400">${marks}<span>Now</span></div>
          </div>
        </div>

        <div class="card">
          <div class="card-head"><div class="card-title">Device</div>${pages.cameras.status(camera)}</div>
          <dl class="p-5 grid grid-cols-2 md:grid-cols-3 gap-x-8 gap-y-4 text-sm">
            ${Object.entries({
              ...pages.cameras.facts(camera),
              'Average over this time': total ? `${(frames / total / 60).toFixed(1)} pictures per second` : '—',
              'Last picture': camera.last_connected_at ? ui.when(camera.last_connected_at) : 'never',
              'Crossings waiting to be sent': camera.crossings_waiting,
            }).map(([k, v]) => `<div><dt class="text-xs text-stone-500">${k}</dt><dd class="mt-0.5 font-medium">${ui.esc(v)}</dd></div>`).join('')}
          </dl>
        </div>
      </div>`;
  },
};
