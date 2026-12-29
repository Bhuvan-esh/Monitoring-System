// Live view: the camera picture with a box and, once recognised, a name for everybody in it, and the gate line.
// The picture is the one the vision worker analysed, and the boxes come beside it (api: /live/{id}/tracks).
window.pages = window.pages || {};

pages.live = {
  title: 'Live view',
  sub: 'Camera picture with the people in it, and the line that counts entries and exits',

  async render(view) {
    const [settings, cam] = await Promise.all([api.settings(), api.camera()]);
    const source = cam.stream;
    const typeLabel = { mjpeg: 'MJPEG', hls: 'HLS', webrtc: 'WebRTC' }[source.type] || source.type;
    const mayDraw = api.can('admin') && !cam.overridden; // the line belongs to the gate camera's own picture

    view.innerHTML = `
      <div class="grid grid-cols-1 xl:grid-cols-[1fr_340px] gap-4 fade-in">
        <div class="space-y-4">
          <div class="card overflow-hidden">
            <div class="card-head">
              <div class="flex items-center gap-3">
                <span id="live-pill" class="pill pill-gray">CONNECTING</span>
                <div>
                  <div class="card-title">${ui.esc(cam.name)} · ${ui.esc(cam.room)}</div>
                  <div class="card-sub">${ui.esc([cam.brand, cam.width && `${cam.width}×${cam.height}`, cam.analysed_fps != null && `${cam.analysed_fps} pictures per second`].filter(Boolean).join(' · '))}</div>
                </div>
              </div>
              <div class="flex items-center gap-2">
                <span class="pill pill-blue">${ui.esc(typeLabel)}${cam.overridden ? ' · test URL' : ''}</span>
                <a href="#/cameras" class="btn btn-secondary !py-1 !px-2.5 text-xs">${ui.icon('settings', 'h-3.5 w-3.5')} Camera setup</a>
              </div>
            </div>
            <div class="p-3">
              <div id="video-box" class="relative rounded-xl overflow-hidden bg-stone-900">
                <canvas id="live-canvas" width="960" height="540"
                  class="w-full aspect-video block absolute inset-0 h-full"></canvas>
                <div id="conn-overlay" class="hidden absolute inset-0 grid place-items-center text-center text-stone-200 pointer-events-none">
                  <div><div class="mx-auto h-8 w-8 rounded-full border-2 border-stone-500 border-t-white animate-spin"></div>
                  <div id="conn-text" class="mt-3 text-sm">Connecting to camera…</div>
                  <div id="conn-detail" class="mt-1 text-xs text-stone-400"></div></div>
                </div>
                <div class="absolute top-3 left-3 flex gap-2 pointer-events-none">
                  <span id="ov-light"></span>
                  <span id="ov-time" class="pill bg-white/90 text-stone-700 num"></span>
                </div>
                <div id="draw-hint" class="hidden absolute bottom-3 left-1/2 -translate-x-1/2 pill bg-ink text-white pointer-events-none">
                  Drag along the ground, across the whole gate</div>
              </div>
            </div>

            <div class="px-5 py-4 border-t border-stone-100 flex flex-wrap items-center gap-x-6 gap-y-3 text-sm">
              <div class="flex items-center gap-3">
                <span class="text-stone-500">Gate line</span>
                <span id="line-state"></span>
              </div>
              ${mayDraw ? `<div class="flex items-center gap-2">
                <button id="draw-btn" class="btn btn-secondary !py-1.5">Draw line</button>
                <button id="flip-btn" class="btn btn-secondary !py-1.5">Flip inside</button>
                <button id="remove-btn" class="btn btn-secondary !py-1.5">Remove</button>
                <button id="save-btn" class="hidden btn btn-primary !py-1.5">Save line</button>
                <button id="cancel-btn" class="hidden btn btn-secondary !py-1.5">Cancel</button>
              </div><div id="line-msg"></div>` : ''}
            </div>
            <div id="mode-note" class="px-5 pb-4 -mt-1 text-xs text-stone-400"></div>
          </div>
        </div>

        <div class="space-y-4">
          <div class="grid grid-cols-3 gap-3">
            <div class="card p-4"><div class="kpi-label">In view</div><div id="st-people" class="text-2xl font-semibold num mt-1">–</div></div>
            <div class="card p-4"><div class="kpi-label">Identified</div><div id="st-known" class="text-2xl font-semibold num mt-1 text-brand-600">–</div></div>
            <div class="card p-4"><div class="kpi-label">No name</div><div id="st-unknown" class="text-2xl font-semibold num mt-1 text-stone-500">–</div></div>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">Recognised now</div><div class="card-sub">Filled in from the directory. Seeing somebody here records nothing</div></div></div>
            <ul id="live-known" class="divide-y divide-stone-100"></ul>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">Entries &amp; exits</div><div class="card-sub">Updates as people move</div></div></div>
            <ul id="live-events" class="divide-y divide-stone-100 max-h-[460px] overflow-y-auto"></ul>
          </div>
        </div>
      </div>`;

    const evList = view.querySelector('#live-events');
    const [firstEvents, stopEvents] = ui.live(async () => (await api.events()).slice(0, 20), (feed) => {
      evList.innerHTML = feed.map((e) => `
        <li class="px-5 py-3 flex items-center gap-3 text-sm">
          ${ui.avatar(e.person_name)}
          <div class="min-w-0 flex-1">
            <div class="truncate font-medium ${e.person_name ? '' : 'text-stone-500'}">${ui.esc(e.person_name || ui.RESULTS[e.identity_result])}</div>
            <div class="text-xs text-stone-400 num">${ui.time(e.ts)}${e.faculty_id ? ' · ' + ui.esc(e.faculty_id) : ''}</div>
          </div>
          ${ui.typeBadge(e)}
        </li>`).join('') || ui.empty('No crossings yet today');
    }, 3000);
    firstEvents.catch((err) => { evList.innerHTML = ui.empty(ui.esc(err.message)); });

    const tickClock = () => { const t = view.querySelector('#ov-time'); if (t) t.textContent = new Date().toLocaleTimeString([], { timeZone: ui.zone }); };
    tickClock();
    const clockTimer = setInterval(tickClock, 1000);

    const canvas = view.querySelector('#live-canvas');
    const ctx = canvas.getContext('2d');
    const W = canvas.width, H = canvas.height;

    // Where the picture is inside the canvas: a picture that is not 16:9 has bars beside or above it.
    let player = null, latest = null;
    let directory = {}, asked = 0, drawn = null;      // for showKnown
    const picture = () => {
      const el = player?.el;
      const w = latest?.w || el?.naturalWidth || el?.videoWidth || cam.width || W;
      const h = latest?.h || el?.naturalHeight || el?.videoHeight || cam.height || H;
      const k = Math.min(W / w, H / h);
      return { x: (W - w * k) / 2, y: (H - h * k) / 2, w: w * k, h: h * k, k };
    };

    // ---------- gate line, kept as shares of the picture like in the backend ----------
    let saved = settings.movement.door_line; // {x1,y1,x2,y2,inward: 1|-1} | null
    let door = saved;
    let drawing = false, dragStart = null, dragNow = null, playing = false;
    const $ = (id) => view.querySelector('#' + id);

    const applyLine = () => {
      const changed = JSON.stringify(door) !== JSON.stringify(saved);
      $('line-state').innerHTML = changed ? '<span class="pill pill-amber">Not saved yet</span>'
        : saved ? '<span class="pill pill-green">In use</span>' : '<span class="pill pill-gray">Not drawn</span>';
      $('mode-note').textContent = door ? 'A person is counted when their feet cross the line: towards the green side is an entry, away from it is an exit.'
        : mayDraw ? 'Nothing is counted until the line is drawn on the ground across the gate.' : 'Nothing is counted until an administrator draws the line.';
      if (!mayDraw) return;
      $('draw-btn').disabled = !playing; // a line drawn without seeing the gate would be a guess
      $('draw-btn').title = playing ? '' : 'Needs the camera picture';
      $('flip-btn').disabled = $('remove-btn').disabled = !door;
      ['save-btn', 'cancel-btn'].forEach((id) => $(id).classList.toggle('hidden', !changed));
    };
    const stopDrawing = () => {
      drawing = false; dragStart = dragNow = null;
      canvas.style.cursor = '';
      $('draw-hint').classList.add('hidden');
      applyLine();
    };
    if (mayDraw) {
      $('draw-btn').addEventListener('click', () => {
        drawing = true;
        canvas.style.cursor = 'crosshair';
        $('draw-hint').classList.remove('hidden');
      });
      $('flip-btn').addEventListener('click', () => { door = { ...door, inward: -door.inward }; applyLine(); });
      $('cancel-btn').addEventListener('click', () => { door = saved; stopDrawing(); });
      $('save-btn').addEventListener('click', () => ui.attempt($('save-btn'), $('line-msg'), async () => {
        saved = door = (await api.saveMovement(door)).door_line;
        applyLine();
      }));
      $('remove-btn').addEventListener('click', () => ui.confirm('Remove the gate line?', 'Entries and exits are not counted until a new line is saved.', 'Remove', async () => {
        saved = door = (await api.saveMovement(null)).door_line;
        applyLine();
      }, true));
      const toCanvas = (ev) => {
        const box = canvas.getBoundingClientRect(), p = picture();
        const inside = (v, from, size) => Math.min(from + size, Math.max(from, v));
        return { x: inside(((ev.clientX - box.left) / box.width) * W, p.x, p.w), y: inside(((ev.clientY - box.top) / box.height) * H, p.y, p.h) };
      };
      canvas.addEventListener('pointerdown', (ev) => {
        if (!drawing) return;
        canvas.setPointerCapture(ev.pointerId);
        dragStart = dragNow = toCanvas(ev);
      });
      canvas.addEventListener('pointermove', (ev) => { if (dragStart) dragNow = toCanvas(ev); });
      canvas.addEventListener('pointerup', (ev) => {
        if (!dragStart) return;
        const end = toCanvas(ev), p = picture();
        if (Math.hypot((end.x - dragStart.x) / p.w, (end.y - dragStart.y) / p.h) >= 0.05) {
          const share = (v, from, size) => Math.round(((v - from) / size) * 1e4) / 1e4;
          door = { x1: share(dragStart.x, p.x, p.w), y1: share(dragStart.y, p.y, p.h), x2: share(end.x, p.x, p.w), y2: share(end.y, p.y, p.h), inward: 1 };
        }
        stopDrawing();
      });
    }

    const onCanvas = () => {
      if (!door) return null;
      const p = picture();
      return { x1: p.x + door.x1 * p.w, y1: p.y + door.y1 * p.h, x2: p.x + door.x2 * p.w, y2: p.y + door.y2 * p.h, inward: door.inward };
    };
    const drawDoor = () => {
      const line = dragStart && dragNow ? { x1: dragStart.x, y1: dragStart.y, x2: dragNow.x, y2: dragNow.y } : onCanvas();
      if (!line) return;
      ctx.save();
      ctx.lineWidth = 3; ctx.strokeStyle = '#fafaf9'; ctx.setLineDash(dragStart ? [8, 6] : []);
      ctx.beginPath(); ctx.moveTo(line.x1, line.y1); ctx.lineTo(line.x2, line.y2); ctx.stroke();
      ctx.setLineDash([]);
      if (!dragStart) {
        // arrow pointing to the inside
        const mx = (line.x1 + line.x2) / 2, my = (line.y1 + line.y2) / 2;
        const len = Math.hypot(line.x2 - line.x1, line.y2 - line.y1);
        const nx = (-(line.y2 - line.y1) / len) * line.inward, ny = ((line.x2 - line.x1) / len) * line.inward;
        ctx.strokeStyle = '#34d399'; ctx.fillStyle = '#34d399'; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.moveTo(mx, my); ctx.lineTo(mx + nx * 36, my + ny * 36); ctx.stroke();
        ctx.beginPath(); ctx.arc(mx + nx * 36, my + ny * 36, 5, 0, Math.PI * 2); ctx.fill();
        ctx.font = '600 12px Inter, sans-serif';
        ctx.fillText('Inside', mx + nx * 46 - 16, my + ny * 46 + 4);
        ctx.fillStyle = '#fafaf9';
        ctx.fillText('Gate', line.x1 + 6, line.y1 - 8);
      }
      ctx.restore();
    };

    // ---------- picture and boxes ----------
    const overlayEl = $('conn-overlay'), pill = $('live-pill');
    player = Player.mount($('video-box'), source, (state, detail) => {
      playing = state === 'playing';
      if (!playing) { latest = null; showCounts(); }
      overlayEl.classList.toggle('hidden', playing);
      $('conn-text').textContent = state === 'error' ? 'No camera picture' : 'Connecting to camera…';
      $('conn-detail').textContent = state === 'error' ? detail : '';
      pill.className = `pill ${playing ? 'pill-red' : 'pill-gray'}`;
      pill.innerHTML = playing ? '<span class="dot animate-pulse"></span>LIVE' : state === 'error' ? 'OFFLINE' : 'CONNECTING';
      applyLine();
    });
    // The saved details of everybody who has a name in the picture right now.
    function showKnown() {
      const known = (latest?.tracks || []).filter((t) => t.person_id);
      if (known.some((t) => !directory[t.person_id]) && Date.now() - asked > 5000) {
        asked = Date.now();
        api.people().then((all) => { directory = Object.fromEntries(all.map((p) => [p.id, p])); showKnown(); }).catch(() => {});
      }
      const html = known.map((t) => {
        const p = directory[t.person_id] || {};
        const line = (label, value) => `<div class="flex justify-between gap-3"><dt class="text-stone-500">${label}</dt><dd class="text-right font-medium">${ui.esc(value || '—')}</dd></div>`;
        return `<li class="px-5 py-4 text-sm" data-known="${t.person_id}">
          <div class="flex items-center gap-3">${ui.avatar(t.name)}<div class="min-w-0 flex-1 truncate font-medium">${ui.esc(t.name)}</div></div>
          <dl class="mt-3 space-y-1">${line('Faculty ID', p.faculty_id)}${line('Department', p.department)}${line('Designation', p.designation)}
            <div class="flex justify-between gap-3"><dt class="text-stone-500">Match confidence</dt><dd>${ui.score(t.score)}</dd></div></dl></li>`;
      }).join('') || ui.empty('Nobody recognised in the picture');
      if (html !== drawn) $('live-known').innerHTML = drawn = html;
    }
    function showCounts() {
      showKnown();
      const people = latest?.tracks, known = people?.filter((t) => t.name).length;
      $('st-people').textContent = people ? people.length : '–';
      $('st-known').textContent = people ? known : '–';
      $('st-unknown').textContent = people ? people.length - known : '–';
      $('ov-light').innerHTML = latest?.light ? ui.lightBadge(latest.light) : '';
    }
    const stopTracks = cam.tracks_ws ? Player.tracks(cam.tracks_ws, (f) => { latest = f; showCounts(); },
      (state) => { if (state === 'closed') { latest = null; showCounts(); } }) : () => {};

    const WHY = { dark: 'Too dark for faces', not_seen: 'No face visible', small: 'Face too small', blurred: 'Face blurred', uncertain: 'Not certain' };
    const overlay = setInterval(() => {
      ctx.clearRect(0, 0, W, H);
      const p = picture();
      for (const t of latest?.tracks || []) {
        const color = t.name ? '#34d399' : t.unrecognised ? '#fb923c' : '#fbbf24';
        const b = { x: p.x + t.x * p.k, y: p.y + t.y * p.k, w: t.w * p.k, h: t.h * p.k };
        ctx.strokeStyle = color; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.roundRect(b.x, b.y, b.w, b.h, 6); ctx.stroke();
        const id = directory[t.person_id]?.faculty_id;
        const label = t.name ? t.name + (id ? ` · ${id}` : '') : (t.unrecognised ? 'Not recognised' : WHY[t.why] ? WHY[t.why] + (t.why === 'small' ? ` (${t.face_px} px)` : '') : 'No name yet');
        ctx.font = '600 12px Inter, sans-serif';
        ctx.fillStyle = color;
        ctx.beginPath(); ctx.roundRect(b.x, b.y - 22, ctx.measureText(label).width + 14, 18, 5); ctx.fill();
        ctx.fillStyle = '#1c1b19'; ctx.fillText(label, b.x + 7, b.y - 9);
      }
      drawDoor();
    }, 66);
    return () => { clearInterval(clockTimer); clearInterval(overlay); stopTracks(); stopEvents(); player.destroy(); };
  },
};
