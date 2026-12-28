// Cameras: connection status, a test made by the vision worker, a stream preview, and a way to point this browser
// at another stream. The camera's address and login stay in .env on the server (PRD §12).
window.pages = window.pages || {};

pages.cameras = {
  title: 'Cameras',
  sub: 'Is the gate camera connected, and what does it send?',

  status(c) {
    const [text, cls] = {
      online: ['<span class="dot"></span>Online', 'pill-green'], offline: ['No picture', 'pill-red'], switched_off: ['Switched off', 'pill-gray'],
      finished: ['Recording ended', 'pill-gray'], worker_silent: ['Vision worker not running', 'pill-red'],
    }[c.status];
    return `<span class="pill ${cls}">${text}</span>`;
  },
  facts: (c) => ({
    Name: c.name, Location: c.room, Model: c.brand, Resolution: c.width ? `${c.width}×${c.height}` : 'not known yet',
    'Pictures analysed': c.analysed_fps == null ? '—' : `${c.analysed_fps} per second`, Connection: c.transport,
  }),

  async render(view) {
    const cameras = await api.cameras();
    const override = api.streamOverride();
    const typeName = { mjpeg: 'MJPEG', hls: 'HLS', webrtc: 'WebRTC (WHEP)' };
    const admin = api.can('admin');
    const statusPill = (c) => pages.cameras.status(c) + (c.overridden ? '<span class="pill pill-blue">Test stream URL</span>' : '');
    let preview = null;

    view.innerHTML = `
      <div class="space-y-6 fade-in">
        ${cameras.map((c) => `
        <div class="card overflow-hidden">
          <div class="card-head">
            <div class="flex items-center gap-3">
              <span class="h-9 w-9 rounded-lg bg-canvas grid place-items-center text-stone-500">${ui.icon('video')}</span>
              <div><div class="card-title">${ui.esc(c.name)}</div><div class="card-sub">${ui.esc(c.room)}</div></div>
            </div>
            <div class="flex items-center gap-2">
              <span id="status-${c.id}" class="flex gap-2">${statusPill(c)}</span>
              ${admin ? `<button class="btn btn-secondary" data-test="${c.id}">${ui.icon('activity')} Test connection</button>` : ''}
              <button class="btn btn-secondary" data-preview="${c.id}">${ui.icon('video')} Preview</button>
            </div>
          </div>
          <div class="grid grid-cols-1 lg:grid-cols-[1fr_420px]">
            <dl class="p-5 grid grid-cols-2 gap-x-8 gap-y-4 text-sm">
              ${Object.entries({
                ...pages.cameras.facts(c), 'Last picture': c.last_connected_at ? ui.when(c.last_connected_at) : 'never',
                'Browser playback': typeName[c.stream.type] || c.stream.type,
                'Crossings waiting to be sent': c.crossings_waiting, 'Crossings not stored': c.crossings_failed,
              }).map(([k, v]) => `<div><dt class="text-xs text-stone-500">${k}</dt><dd class="mt-0.5 font-medium">${ui.esc(v)}</dd></div>`).join('')}
              ${c.detail && c.status !== 'online' ? `<div class="col-span-2"><dt class="text-xs text-stone-500">What the vision worker says</dt><dd class="mt-0.5">${ui.esc(c.detail)}</dd></div>` : ''}
              <div class="col-span-2"><dt class="text-xs text-stone-500">Address and login</dt>
                <dd class="mt-0.5">Only in the settings file on the server. They are never shown here.</dd></div>
              ${c.overridden ? `<div class="col-span-2"><dt class="text-xs text-stone-500">Stream URL</dt><dd class="mt-0.5 font-mono text-xs break-all">${ui.esc(c.stream.url)}</dd></div>` : ''}
              <div class="col-span-2" id="test-result-${c.id}"></div>
            </dl>
            <div class="p-3 lg:border-l border-stone-100">
              <div id="preview-${c.id}" class="relative rounded-xl overflow-hidden bg-stone-900 aspect-video grid place-items-center text-xs text-stone-400">
                <span data-ph>Press Preview to play the stream here</span>
              </div>
              <div id="preview-status-${c.id}" class="mt-2 text-xs text-stone-500"></div>
            </div>
          </div>
        </div>`).join('')}

        ${admin ? `<div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <form id="override-form" class="card self-start">
            <div class="card-head"><div><div class="card-title">Try another stream</div>
              <div class="card-sub">For testing a stream program on this computer. It changes the picture in this browser only, not what is counted.</div></div></div>
            <div class="p-5 space-y-4 text-sm">
              <label class="block"><span class="font-medium text-stone-700">Format</span>
                <select name="type" class="input mt-1.5">
                  <option value="webrtc">WebRTC (WHEP) · lowest delay</option>
                  <option value="hls">HLS · works everywhere, few seconds delay</option>
                  <option value="mjpeg">MJPEG · simplest</option>
                </select></label>
              <label class="block"><span class="font-medium text-stone-700">Stream URL</span>
                <input name="url" class="input mt-1.5 font-mono text-xs" placeholder="http://127.0.0.1:8889/cam1/whep" value="${ui.esc(override?.url || '')}" /></label>
              <div id="override-msg"></div>
              <div class="flex gap-2">
                <button class="btn btn-primary" type="submit">Save and preview</button>
                <button class="btn btn-secondary" type="button" id="override-clear" ${override ? '' : 'disabled'}>Back to the gate camera</button>
              </div>
              <p class="text-xs text-stone-500">Browsers cannot open <span class="font-mono">rtsp://</span> links. Use the program's WebRTC, HLS or MJPEG address on 127.0.0.1. Never paste the camera password here.</p>
            </div>
          </form>

          <div class="card self-start">
            <div class="card-head"><div><div class="card-title">Connecting the camera</div><div class="card-sub">Four steps</div></div></div>
            <ol class="p-5 space-y-4 text-sm">
              ${[
                ['Fill in the private settings file', '<span class="font-mono text-xs">CAMERA_SOURCE</span>, <span class="font-mono text-xs">CAMERA_USERNAME</span> and <span class="font-mono text-xs">CAMERA_PASSWORD</span> in <span class="font-mono text-xs">fpf-private\\.env</span>, outside OneDrive. The login never goes into this page.'],
                ['Check the camera', 'On the college network, run <span class="font-mono text-xs">python scripts/test_stream.py</span>. It names the step that fails.'],
                ['Switch it on', 'Set <span class="font-mono text-xs">CAMERA_LIVE=true</span> in the same file and run <span class="font-mono text-xs">docker compose up -d vision</span>. The status above turns to Online.'],
                ['Draw the gate line', 'Open the <a href="#/live" class="font-medium text-brand-600 hover:text-brand-700">Live view</a> and draw the line across the gate. Counting starts within seconds.'],
              ].map(([t, d], i) => `
                <li class="flex gap-3">
                  <span class="h-6 w-6 shrink-0 rounded-full bg-brand-50 text-brand-700 grid place-items-center text-xs font-semibold">${i + 1}</span>
                  <div><div class="font-medium">${t}</div><div class="text-stone-500 mt-0.5">${d}</div></div>
                </li>`).join('')}
            </ol>
          </div>
        </div>` : ''}
      </div>`;

    // server-side test
    view.querySelectorAll('[data-test]').forEach((b) => b.addEventListener('click', async () => {
      const id = +b.dataset.test;
      const out = view.querySelector(`#test-result-${id}`);
      out.innerHTML = '<span class="text-xs text-stone-500">Testing…</span>';
      try {
        const r = await api.testCamera(id);
        out.innerHTML = r.ok
          ? `<div class="rounded-lg bg-brand-50 border border-brand-100 px-3 py-2 text-xs text-brand-700">${ui.esc(['It works: ' + r.width + '×' + r.height, r.fps && r.fps + ' fps', r.codec].filter(Boolean).join(' · '))}. ${ui.esc(r.note || '')}</div>`
          : `<div class="rounded-lg bg-amber-50 border border-amber-200 px-3 py-2 text-xs text-amber-800">${ui.esc(r.reason || 'Could not open the stream.')}</div>`;
      } catch (err) {
        out.innerHTML = `<div class="rounded-lg bg-red-50 border border-red-200 px-3 py-2 text-xs text-red-700">${ui.esc(err.message)}</div>`;
      }
    }));

    // browser-side preview with the same player the live view uses
    const startPreview = (c) => {
      preview?.destroy();
      const box = view.querySelector(`#preview-${c.id}`);
      const status = view.querySelector(`#preview-status-${c.id}`);
      box.querySelector('[data-ph]')?.remove();
      preview = Player.mount(box, c.stream, (state, detail) => {
        status.innerHTML = state === 'playing' ? '<span class="text-brand-700 font-medium">Playing</span>'
          : state === 'error' ? `<span class="text-red-700">Not reachable: ${ui.esc(detail)}. Retrying every 5 s.</span>` : 'Connecting…';
      });
    };
    view.querySelectorAll('[data-preview]').forEach((b) => b.addEventListener('click', () =>
      startPreview(cameras.find((c) => c.id === +b.dataset.preview))));

    const [first, stopStatus] = ui.live(async () => (await api.cameras()).map((c) => ({ id: c.id, status: c.status, overridden: c.overridden })),
      (list) => list.forEach((c) => { view.querySelector(`#status-${c.id}`).innerHTML = statusPill(c); }));
    first.catch(() => {});
    const leave = () => { stopStatus(); preview?.destroy(); };

    // another stream, for this browser only
    if (!admin) return leave;
    const form = view.querySelector('#override-form');
    if (override) form.type.value = override.type;
    const msg = view.querySelector('#override-msg');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const url = form.url.value.trim();
      if (/^rtsp:/i.test(url)) {
        msg.innerHTML = '<span class="text-xs text-red-700">That is an RTSP link. Browsers cannot play it; use the bridge URL (WebRTC, HLS or MJPEG).</span>';
        return;
      }
      if (/\/\/[^/]*:[^/]*@/.test(url)) {
        msg.innerHTML = '<span class="text-xs text-red-700">Remove the username and password from the URL. Credentials belong in .env on the server.</span>';
        return;
      }
      if (!/^http:\/\/127\.0\.0\.1:(8888|8889|8890)\//i.test(url)) {
        msg.innerHTML = '<span class="text-xs text-red-700">Enter an address that starts with http://127.0.0.1:8888/, :8889/ or :8890/.</span>';
        return;
      }
      api.setStreamOverride({ type: form.type.value, url });
      const list = await api.cameras();
      cameras.splice(0, cameras.length, ...list);
      msg.innerHTML = '<span class="text-xs text-brand-700">Saved. The live view now uses this stream.</span>';
      view.querySelector('#override-clear').disabled = false;
      startPreview(cameras[0]);
    });
    view.querySelector('#override-clear').addEventListener('click', () => {
      api.setStreamOverride(null);
      window.dispatchEvent(new HashChangeEvent('hashchange'));
    });

    return leave;
  },
};
