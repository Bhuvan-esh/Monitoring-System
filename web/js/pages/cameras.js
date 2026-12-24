// Cameras: connection status, a server-side RTSP test, a stream preview, and a way to point the
// dashboard at a stream bridge before the backend exists. RTSP credentials stay in .env (PRD §12).
window.pages = window.pages || {};

pages.cameras = {
  title: 'Cameras',
  sub: 'Connect the RTSP camera and choose how the dashboard plays it',

  async render(view) {
    const cameras = await api.cameras();
    const override = api.streamOverride();
    const typeName = { simulated: 'Simulated (no camera yet)', mjpeg: 'MJPEG', hls: 'HLS', webrtc: 'WebRTC (WHEP)' };
    const statusPill = (c) => c.overridden ? '<span class="pill pill-blue">Test stream URL</span>'
      : { online: '<span class="pill pill-green"><span class="dot"></span>Online</span>',
          offline: '<span class="pill pill-red">Offline</span>',
          not_connected: '<span class="pill pill-gray">Not connected</span>' }[c.status] || '';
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
              ${statusPill(c)}
              <button class="btn btn-secondary" data-test="${c.id}">${ui.icon('activity')} Test connection</button>
              <button class="btn btn-secondary" data-preview="${c.id}">${ui.icon('video')} Preview</button>
            </div>
          </div>
          <div class="grid grid-cols-1 lg:grid-cols-[1fr_420px]">
            <dl class="p-5 grid grid-cols-2 gap-x-8 gap-y-4 text-sm">
              ${Object.entries({
                Model: c.brand, Resolution: c.resolution, 'Frame rate': `${c.fps} fps`, Transport: c.transport,
                'Browser playback': typeName[c.stream?.type] || c.stream?.type,
                'Live boxes feed': c.tracks_ws ? 'WebSocket' : c.stream?.type === 'mjpeg' ? 'Drawn into the picture' : '—',
              }).map(([k, v]) => `<div><dt class="text-xs text-stone-500">${k}</dt><dd class="mt-0.5 font-medium">${ui.esc(v)}</dd></div>`).join('')}
              <div class="col-span-2"><dt class="text-xs text-stone-500">RTSP source (set in .env, masked)</dt>
                <dd class="mt-0.5 font-mono text-xs">${ui.esc(c.rtsp_masked)}</dd></div>
              ${c.stream?.url ? `<div class="col-span-2"><dt class="text-xs text-stone-500">Stream URL</dt><dd class="mt-0.5 font-mono text-xs break-all">${ui.esc(c.stream.url)}</dd></div>` : ''}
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

        <div class="grid grid-cols-1 xl:grid-cols-2 gap-4">
          <form id="override-form" class="card self-start">
            <div class="card-head"><div><div class="card-title">Try a stream URL</div>
              <div class="card-sub">Point the dashboard at a stream bridge now, before the backend is built. Saved in this browser only.</div></div></div>
            <div class="p-5 space-y-4 text-sm">
              <label class="block"><span class="font-medium text-stone-700">Format</span>
                <select name="type" class="input mt-1.5">
                  <option value="webrtc">WebRTC (WHEP) · lowest delay</option>
                  <option value="hls">HLS · works everywhere, few seconds delay</option>
                  <option value="mjpeg">MJPEG · simplest</option>
                </select></label>
              <label class="block"><span class="font-medium text-stone-700">Stream URL</span>
                <input name="url" class="input mt-1.5 font-mono text-xs" placeholder="http://127.0.0.1:8889/cam1/whep" value="${ui.esc(override?.url || '')}" /></label>
              <label class="block"><span class="font-medium text-stone-700">Live boxes WebSocket <span class="text-stone-400 font-normal">(optional)</span></span>
                <input name="tracks_ws" class="input mt-1.5 font-mono text-xs" placeholder="ws://127.0.0.1:8000/api/live/1/tracks" value="${ui.esc(override?.tracks_ws || '')}" /></label>
              <div id="override-msg"></div>
              <div class="flex gap-2">
                <button class="btn btn-primary" type="submit">Save and preview</button>
                <button class="btn btn-secondary" type="button" id="override-clear" ${override ? '' : 'disabled'}>Back to simulated</button>
              </div>
              <p class="text-xs text-stone-500">Browsers cannot open <span class="font-mono">rtsp://</span> links. Use the bridge's WebRTC, HLS or MJPEG URL. Never paste the camera password here.</p>
            </div>
          </form>

          <div class="card self-start">
            <div class="card-head"><div><div class="card-title">Connecting the camera later</div><div class="card-sub">Four steps, no dashboard changes needed</div></div></div>
            <ol class="p-5 space-y-4 text-sm">
              ${[
                ['Put the camera address in <span class="font-mono text-xs">.env</span>', '<span class="font-mono text-xs">CAMERA_RTSP_URL</span> (main stream, for recognition) and <span class="font-mono text-xs">CAMERA_RTSP_SUB_URL</span> (sub stream, for the live view). CP Plus serves the stream at the RTSP root path.'],
                ['Check the stream opens', 'Run <span class="font-mono text-xs">python scripts/test_stream.py</span>, or open the URL in VLC.'],
                ['Pick how the browser plays it', '<b>MJPEG</b> from our FastAPI (simplest, boxes drawn in) or <b>WebRTC / HLS</b> from the MediaMTX bridge: <span class="font-mono text-xs">docker compose --profile media up -d media</span>.'],
                ['Set it in <span class="font-mono text-xs">config/settings.yaml</span>', '<span class="font-mono text-xs">live.playback</span> = mjpeg, webrtc or hls. The backend sends it to the dashboard with <span class="font-mono text-xs">GET /api/cameras</span>, and the live view switches over.'],
              ].map(([t, d], i) => `
                <li class="flex gap-3">
                  <span class="h-6 w-6 shrink-0 rounded-full bg-brand-50 text-brand-700 grid place-items-center text-xs font-semibold">${i + 1}</span>
                  <div><div class="font-medium">${t}</div><div class="text-stone-500 mt-0.5">${d}</div></div>
                </li>`).join('')}
            </ol>
          </div>
        </div>
      </div>`;

    // server-side test
    view.querySelectorAll('[data-test]').forEach((b) => b.addEventListener('click', async () => {
      const id = +b.dataset.test;
      const out = view.querySelector(`#test-result-${id}`);
      out.innerHTML = '<span class="text-xs text-stone-500">Testing…</span>';
      try {
        const r = await api.testCamera(id);
        out.innerHTML = r.ok
          ? `<div class="rounded-lg bg-brand-50 border border-brand-100 px-3 py-2 text-xs text-brand-700">Stream opened: ${ui.esc(r.width)}×${ui.esc(r.height)} · ${ui.esc(r.fps)} fps · ${ui.esc(r.codec || '')}</div>`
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
      if (!c.stream || c.stream.type === 'simulated') {
        status.textContent = 'No stream yet. Connect the backend or save a test stream URL below.';
        return;
      }
      box.querySelector('[data-ph]')?.remove();
      preview = Player.mount(box, c.stream, (state, detail) => {
        status.innerHTML = state === 'playing' ? '<span class="text-brand-700 font-medium">Playing</span>'
          : state === 'error' ? `<span class="text-red-700">Not reachable: ${ui.esc(detail)}. Retrying every 5 s.</span>` : 'Connecting…';
      });
    };
    view.querySelectorAll('[data-preview]').forEach((b) => b.addEventListener('click', () =>
      startPreview(cameras.find((c) => c.id === +b.dataset.preview))));

    // stream override
    const form = view.querySelector('#override-form');
    if (override) form.type.value = override.type;
    const msg = view.querySelector('#override-msg');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const url = form.url.value.trim();
      const ws = form.tracks_ws.value.trim();
      if (/^rtsp:/i.test(url)) {
        msg.innerHTML = '<span class="text-xs text-red-700">That is an RTSP link. Browsers cannot play it; use the bridge URL (WebRTC, HLS or MJPEG).</span>';
        return;
      }
      if (/\/\/[^/]*:[^/]*@/.test(url)) {
        msg.innerHTML = '<span class="text-xs text-red-700">Remove the username and password from the URL. Credentials belong in .env on the server.</span>';
        return;
      }
      if (!/^https?:\/\//i.test(url)) {
        msg.innerHTML = '<span class="text-xs text-red-700">Enter an http(s) URL.</span>';
        return;
      }
      if (ws && !/^wss?:\/\//i.test(ws)) {
        msg.innerHTML = '<span class="text-xs text-red-700">The boxes feed must be a ws:// or wss:// URL.</span>';
        return;
      }
      api.setStreamOverride({ type: form.type.value, url, tracks_ws: ws || null });
      const list = await api.cameras();
      cameras.splice(0, cameras.length, ...list);
      msg.innerHTML = '<span class="text-xs text-brand-700">Saved. The live view now uses this stream.</span>';
      view.querySelector('#override-clear').disabled = false;
      startPreview(cameras[0]);
    });
    view.querySelector('#override-clear').addEventListener('click', () => {
      api.setStreamOverride(null);
      location.hash = '#/cameras';
      pages.cameras.render(view);
    });

    return () => preview?.destroy();
  },
};
