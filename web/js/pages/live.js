// Live view (architecture §7 step 1, §12).
// Until the camera is wired up, a canvas simulates the feed: person boxes with track ids and
// names, light level, and entry/exit events by either the frame-edge rule or a drawn door line.
window.pages = window.pages || {};

pages.live = {
  title: 'Live view',
  sub: 'Camera feed with detected people, their track ids and who they are',

  async render(view) {
    const [events, people, settings, cameras] = await Promise.all([api.events(), api.people(), api.settings(), api.cameras()]);
    const cam = cameras[0];
    const source = cam.stream || { type: 'simulated' };
    const real = source.type !== 'simulated';
    const typeLabel = { simulated: 'Simulated feed', mjpeg: 'MJPEG', hls: 'HLS', webrtc: 'WebRTC' }[source.type] || source.type;
    const mv = settings.movement;
    // A real picture before the backend exists: do not show sample names and counts beside it.
    const pictureOnly = real && api.isMock;

    view.innerHTML = `
      <div class="grid grid-cols-1 xl:grid-cols-[1fr_340px] gap-4 fade-in">
        <div class="space-y-4">
          <div class="card overflow-hidden">
            <div class="card-head">
              <div class="flex items-center gap-3">
                <span id="live-pill" class="pill pill-red"><span class="dot animate-pulse"></span>LIVE</span>
                <div>
                  <div class="card-title">${ui.esc(cam.name)} · ${ui.esc(cam.room)}</div>
                  <div class="card-sub">${pictureOnly ? 'Real picture · people are not detected yet' : `${ui.esc(cam.brand)} · ${ui.esc(cam.resolution)} · ${cam.fps} fps · ${ui.esc(settings.live?.stream || 'sub')} stream`}</div>
                </div>
              </div>
              <div class="flex items-center gap-2">
                <span class="pill ${real ? 'pill-blue' : 'pill-amber'}">${ui.esc(typeLabel)}${cam.overridden ? ' · test URL' : ''}</span>
                <a href="#/cameras" class="btn btn-secondary !py-1 !px-2.5 text-xs">${ui.icon('settings', 'h-3.5 w-3.5')} Camera setup</a>
              </div>
            </div>
            <div class="p-3">
              <div id="video-box" class="relative rounded-xl overflow-hidden bg-stone-900">
                <canvas id="live-canvas" width="960" height="540"
                  class="w-full aspect-video block ${real ? 'absolute inset-0 h-full' : ''}"></canvas>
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
                  Drag across the doorway to draw the door line</div>
              </div>
            </div>

            <div class="px-5 py-4 border-t border-stone-100 flex flex-wrap items-center gap-x-6 gap-y-3 text-sm">
              <div class="flex items-center gap-3">
                <span class="text-stone-500">Entry / exit by</span>
                <div class="seg" id="mode-seg">
                  <button data-mode="frame_edge">Frame edge</button>
                  <button data-mode="door_line">Door line</button>
                </div>
              </div>
              <div id="door-tools" class="hidden flex items-center gap-2">
                <button id="draw-btn" class="btn btn-secondary !py-1.5">Draw line</button>
                <button id="flip-btn" class="btn btn-secondary !py-1.5">Flip inside</button>
              </div>
              ${real ? '' : `
              <div class="flex items-center gap-3 ml-auto">
                <span class="text-stone-500">Room lighting</span>
                <div class="seg" id="light-seg">
                  <button data-light="BRIGHT">Bright</button>
                  <button data-light="DIM">Dim</button>
                  <button data-light="DARK">Dark</button>
                </div>
              </div>`}
            </div>
            <div id="mode-note" class="px-5 pb-4 -mt-1 text-xs text-stone-400"></div>
          </div>
        </div>

        <div class="space-y-4">
          <div class="grid grid-cols-3 gap-3">
            <div class="card p-4"><div class="kpi-label">In view</div><div id="st-people" class="text-2xl font-semibold num mt-1">${pictureOnly ? '–' : 0}</div></div>
            <div class="card p-4"><div class="kpi-label">Identified</div><div id="st-known" class="text-2xl font-semibold num mt-1 text-brand-600">${pictureOnly ? '–' : 0}</div></div>
            <div class="card p-4"><div class="kpi-label">Unknown</div><div id="st-unknown" class="text-2xl font-semibold num mt-1 text-stone-500">${pictureOnly ? '–' : 0}</div></div>
          </div>

          <div class="card">
            <div class="card-head"><div><div class="card-title">Entries &amp; exits</div><div class="card-sub">Updates as people move</div></div></div>
            <ul id="live-events" class="divide-y divide-stone-100 max-h-[460px] overflow-y-auto"></ul>
          </div>
        </div>
      </div>`;

    const evList = view.querySelector('#live-events');
    const feed = pictureOnly ? [] : events.slice(0, 12);
    const renderEvents = () => {
      evList.innerHTML = feed.map((e) => `
        <li class="px-5 py-3 flex items-center gap-3 text-sm fade-in">
          ${ui.avatar(e.person_name)}
          <div class="min-w-0 flex-1">
            <div class="truncate font-medium ${e.person_name ? '' : 'text-stone-500'}">${ui.esc(e.person_name || 'Unrecognised person')}</div>
            <div class="text-xs text-stone-400 num">${ui.time(e.ts)} · track #${e.track_id}</div>
          </div>
          ${ui.dirBadge(e.direction)}
        </li>`).join('') || ui.empty(pictureOnly ? 'Starts when face recognition is connected' : 'No movement yet today');
    };
    renderEvents();

    const tickClock = () => { const t = view.querySelector('#ov-time'); if (t) t.textContent = new Date().toLocaleTimeString(); };
    tickClock();
    const clockTimer = setInterval(tickClock, 1000);

    const canvas = view.querySelector('#live-canvas');
    const ctx = canvas.getContext('2d');
    const W = canvas.width, H = canvas.height;

    // ---------- entry/exit mode + door line ----------
    let mode = mv.mode || 'frame_edge';
    let door = mv.door_line || null; // {x1,y1,x2,y2,inward: 1|-1}
    let drawing = false, dragStart = null, dragNow = null;

    const note = view.querySelector('#mode-note');
    const applyMode = () => {
      view.querySelectorAll('#mode-seg button').forEach((b) => b.classList.toggle('active', b.dataset.mode === mode));
      view.querySelector('#door-tools').classList.toggle('hidden', mode !== 'door_line');
      view.querySelector('#flip-btn').disabled = !door;
      note.textContent = mode === 'frame_edge'
        ? `Door not in view: a track that appears within ${mv.edge_margin_px}px of the edge is an entry; one that leaves there and stays gone ${mv.exit_grace_s}s is an exit.`
        : door ? 'Door in view: crossing the line towards the green side is an entry, away from it is an exit.'
          : 'Draw a line across the doorway to start counting entries and exits.';
    };
    const save = () => api.saveMovement({ mode, door_line: door });
    view.querySelectorAll('#mode-seg button').forEach((b) => b.addEventListener('click', () => {
      mode = b.dataset.mode; applyMode(); save();
      if (mode === 'door_line' && !door) startDraw();
    }));
    const startDraw = () => {
      drawing = true;
      canvas.style.cursor = 'crosshair';
      view.querySelector('#draw-hint').classList.remove('hidden');
    };
    view.querySelector('#draw-btn').addEventListener('click', startDraw);
    view.querySelector('#flip-btn').addEventListener('click', () => {
      if (!door) return;
      door.inward *= -1; save();
    });
    const toCanvas = (ev) => {
      const r = canvas.getBoundingClientRect();
      return { x: ((ev.clientX - r.left) / r.width) * W, y: ((ev.clientY - r.top) / r.height) * H };
    };
    canvas.addEventListener('mousedown', (ev) => { if (drawing) { dragStart = toCanvas(ev); dragNow = dragStart; } });
    canvas.addEventListener('mousemove', (ev) => { if (drawing && dragStart) dragNow = toCanvas(ev); });
    canvas.addEventListener('mouseup', (ev) => {
      if (!drawing || !dragStart) return;
      const end = toCanvas(ev);
      if (Math.hypot(end.x - dragStart.x, end.y - dragStart.y) > 20) {
        door = { x1: Math.round(dragStart.x), y1: Math.round(dragStart.y), x2: Math.round(end.x), y2: Math.round(end.y), inward: 1 };
        save();
      }
      drawing = false; dragStart = dragNow = null;
      canvas.style.cursor = '';
      view.querySelector('#draw-hint').classList.add('hidden');
      applyMode();
    });
    applyMode();

    const sideOf = (x, y) => {
      if (!door) return 0;
      const c = (door.x2 - door.x1) * (y - door.y1) - (door.y2 - door.y1) * (x - door.x1);
      return Math.sign(c) * door.inward; // +1 = inside
    };

    const drawDoor = () => {
      const line = dragStart && dragNow ? { x1: dragStart.x, y1: dragStart.y, x2: dragNow.x, y2: dragNow.y } : (mode === 'door_line' ? door : null);
      if (!line) return;
      ctx.save();
      ctx.lineWidth = 3; ctx.strokeStyle = '#fafaf9'; ctx.setLineDash(dragStart ? [8, 6] : []);
      ctx.beginPath(); ctx.moveTo(line.x1, line.y1); ctx.lineTo(line.x2, line.y2); ctx.stroke();
      ctx.setLineDash([]);
      if (!dragStart && door) {
        // arrow pointing to the inside
        const mx = (door.x1 + door.x2) / 2, my = (door.y1 + door.y2) / 2;
        const len = Math.hypot(door.x2 - door.x1, door.y2 - door.y1);
        const nx = (-(door.y2 - door.y1) / len) * door.inward, ny = ((door.x2 - door.x1) / len) * door.inward;
        ctx.strokeStyle = '#34d399'; ctx.fillStyle = '#34d399'; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.moveTo(mx, my); ctx.lineTo(mx + nx * 36, my + ny * 36); ctx.stroke();
        ctx.beginPath(); ctx.arc(mx + nx * 36, my + ny * 36, 5, 0, Math.PI * 2); ctx.fill();
        ctx.font = '600 12px Inter, sans-serif';
        ctx.fillText('Inside', mx + nx * 46 - 16, my + ny * 46 + 4);
        ctx.fillStyle = '#fafaf9';
        ctx.fillText('Door', door.x1 + 6, door.y1 - 8);
      }
      ctx.restore();
    };

    if (real) {
      // ---------- real camera via the backend or a stream bridge ----------
      const overlayEl = view.querySelector('#conn-overlay');
      const pill = view.querySelector('#live-pill');
      const player = Player.mount(view.querySelector('#video-box'), source, (state, detail) => {
        overlayEl.classList.toggle('hidden', state === 'playing');
        view.querySelector('#conn-text').textContent = state === 'error' ? 'Camera stream unavailable, retrying…' : 'Connecting to camera…';
        view.querySelector('#conn-detail').textContent = state === 'error' ? detail : '';
        pill.className = `pill ${state === 'playing' ? 'pill-red' : 'pill-gray'}`;
        pill.innerHTML = state === 'playing' ? '<span class="dot animate-pulse"></span>LIVE' : state === 'error' ? 'OFFLINE' : 'CONNECTING';
      });
      view.querySelector('#ov-light').innerHTML = '';

      // Boxes: MJPEG from our api has them drawn in already; HLS/WebRTC get them from tracks_ws.
      let latest = null;
      const stopTracks = cam.tracks_ws ? Player.tracks(cam.tracks_ws, (f) => {
        latest = f;
        if (f.light) view.querySelector('#ov-light').innerHTML = ui.lightBadge(f.light);
        const known = f.tracks.filter((t) => t.name).length;
        view.querySelector('#st-people').textContent = f.tracks.length;
        view.querySelector('#st-known').textContent = known;
        view.querySelector('#st-unknown').textContent = f.tracks.length - known;
      }) : () => {};

      const overlay = setInterval(() => {
        ctx.clearRect(0, 0, W, H);
        if (latest) {
          const sx = W / latest.w, sy = H / latest.h;
          for (const t of latest.tracks) {
            const color = t.name ? '#34d399' : '#fbbf24';
            const b = { x: t.x * sx, y: t.y * sy, w: t.w * sx, h: t.h * sy };
            ctx.strokeStyle = color; ctx.lineWidth = 2;
            ctx.beginPath(); ctx.roundRect(b.x, b.y, b.w, b.h, 6); ctx.stroke();
            const label = `#${t.id} ${t.name ? t.name.split(' ')[0] : 'unknown'}`;
            ctx.font = '600 12px Inter, sans-serif';
            ctx.fillStyle = color;
            ctx.beginPath(); ctx.roundRect(b.x, b.y - 22, ctx.measureText(label).width + 14, 18, 5); ctx.fill();
            ctx.fillStyle = '#1c1b19'; ctx.fillText(label, b.x + 7, b.y - 9);
          }
        }
        drawDoor();
      }, 66);
      return () => { clearInterval(clockTimer); clearInterval(overlay); stopTracks(); player.destroy(); };
    }

    // ---------- simulation ----------
    const edge = mv.edge_margin_px;
    const minFrames = mv.min_track_frames;
    let light = 'BRIGHT';
    let nextTrack = 200;
    let frame = 0;
    const roster = people.filter((p) => p.role === 'student');

    const setLight = (l) => {
      light = l;
      view.querySelectorAll('#light-seg button').forEach((b) => b.classList.toggle('active', b.dataset.light === l));
      view.querySelector('#ov-light').innerHTML = ui.lightBadge(l);
    };
    view.querySelectorAll('#light-seg button').forEach((b) => b.addEventListener('click', () => setLight(b.dataset.light)));
    setLight('BRIGHT');

    const seats = [];
    for (let r = 0; r < 3; r++) for (let c = 0; c < 5; c++) seats.push({ x: 150 + c * 165, y: 215 + r * 105, r });

    const tracks = [];
    const makeTrack = (opts) => {
      const person = Math.random() < 0.15 ? null : roster[Math.floor(Math.random() * roster.length)];
      return {
        id: nextTrack++, person, born: frame, raised: false, side: null,
        score: person ? 0.5 + Math.random() * 0.35 : 0.2 + Math.random() * 0.15,
        ...opts,
      };
    };
    seats.filter(() => Math.random() < 0.45).forEach((s) => {
      const scale = 0.75 + s.r * 0.13;
      tracks.push(makeTrack({ x: s.x, y: s.y, scale, seated: true, raised: true, vx: 0, vy: 0, phase: Math.random() * 6 }));
    });

    const spawnWalker = () => {
      const fromLeft = Math.random() < 0.5;
      tracks.push(makeTrack({
        x: fromLeft ? -20 : W + 20, y: 470 + Math.random() * 30, scale: 1.2, seated: false,
        vx: (fromLeft ? 1 : -1) * (2.2 + Math.random() * 1.5), vy: 0, phase: 0,
      }));
    };

    const addEvent = (t, direction) => {
      feed.unshift({
        ts: new Date().toISOString(), direction,
        person_name: light === 'DARK' ? null : t.person?.name ?? null,
        track_id: t.id,
      });
      feed.length = Math.min(feed.length, 20);
      renderEvents();
    };

    const drawRoom = () => {
      const g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, '#d9d4cb'); g.addColorStop(0.35, '#c8c1b5'); g.addColorStop(1, '#a89f91');
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      ctx.fillStyle = '#2f4a40'; ctx.fillRect(260, 30, 440, 110);
      ctx.strokeStyle = '#8a8172'; ctx.lineWidth = 5; ctx.strokeRect(260, 30, 440, 110);
      ctx.fillStyle = '#7a6550';
      for (let r = 0; r < 3; r++) ctx.fillRect(70, 245 + r * 105, W - 140, 14 + r * 3);
    };

    const drawPerson = (t) => {
      const s = t.scale, bob = t.seated ? Math.sin(frame / 20 + t.phase) * 1.5 : Math.sin(frame / 4) * 2;
      const hue = t.person ? ui.hue(t.person.name) : 220;
      const x = t.x, y = t.y + bob;
      ctx.fillStyle = `hsl(${hue} 30% 42%)`;
      ctx.beginPath(); ctx.roundRect(x - 22 * s, y - 20 * s, 44 * s, (t.seated ? 45 : 85) * s, 14 * s); ctx.fill();
      ctx.fillStyle = '#c9a98a';
      ctx.beginPath(); ctx.arc(x, y - 36 * s, 15 * s, 0, Math.PI * 2); ctx.fill();
      ctx.fillStyle = '#2a211b';
      ctx.beginPath(); ctx.arc(x, y - 40 * s, 15 * s, Math.PI, 0); ctx.fill();
      return { x: x - 30 * s, y: y - 58 * s, w: 60 * s, h: (t.seated ? 85 : 125) * s };
    };

    const drawBox = (t, b) => {
      const confirmed = frame - t.born >= minFrames;
      const known = t.person && t.score >= settings.faces.match_threshold && light !== 'DARK';
      const color = !confirmed ? '#e7e5e4' : known ? '#34d399' : '#fbbf24';
      ctx.strokeStyle = color; ctx.lineWidth = 2;
      ctx.setLineDash(confirmed ? [] : [5, 4]);
      ctx.beginPath(); ctx.roundRect(b.x, b.y, b.w, b.h, 6); ctx.stroke();
      ctx.setLineDash([]);
      const who = known ? t.person.name.split(' ')[0] : light === 'DARK' ? 'person' : 'unknown';
      const label = `#${t.id} ${who}`;
      ctx.font = '600 12px Inter, sans-serif';
      const tw = ctx.measureText(label).width + 14;
      ctx.fillStyle = color;
      ctx.beginPath(); ctx.roundRect(b.x, b.y - 22, tw, 18, 5); ctx.fill();
      ctx.fillStyle = '#1c1b19'; ctx.fillText(label, b.x + 7, b.y - 9);
      return known;
    };

    const step = () => {
      frame++;
      if (frame % 110 === 0 && tracks.filter((t) => !t.seated).length < 2) spawnWalker();
      for (const t of tracks) {
        t.x += t.vx; t.y += t.vy;
        const old = frame - t.born >= minFrames;
        if (mode === 'door_line') {
          const side = sideOf(t.x, t.y);
          if (!t.seated && old && side && t.side && side !== t.side) addEvent(t, side > 0 ? 'IN' : 'OUT');
          if (side) t.side = side;
        } else if (!t.seated && !t.raised && old && t.x > edge && t.x < W - edge) {
          t.raised = true; addEvent(t, 'IN');
        }
      }
      if (frame % 300 === 0) {
        const seated = tracks.filter((t) => t.seated);
        if (seated.length > 3) {
          const t = seated[Math.floor(Math.random() * seated.length)];
          t.seated = false; t.scale = 1.2; t.y = 480; t.vx = t.x < W / 2 ? -3 : 3;
        }
      }
      for (let i = tracks.length - 1; i >= 0; i--) {
        const t = tracks[i];
        if (t.x < -40 || t.x > W + 40) {
          if (mode === 'frame_edge' && t.raised) addEvent(t, 'OUT');
          tracks.splice(i, 1);
        }
      }

      drawRoom();
      if (mode === 'frame_edge') {
        ctx.fillStyle = 'rgba(31,138,112,0.10)';
        ctx.fillRect(0, 0, edge, H); ctx.fillRect(W - edge, 0, edge, H);
      }
      tracks.sort((a, b) => a.y - b.y);
      let known = 0;
      const boxes = tracks.map((t) => [t, drawPerson(t)]);
      const shade = { BRIGHT: 0, DIM: 0.5, DARK: 0.82 }[light];
      if (shade) { ctx.fillStyle = `rgba(12,10,9,${shade})`; ctx.fillRect(0, 0, W, H); }
      drawDoor();
      for (const [t, b] of boxes) if (drawBox(t, b)) known++;

      const inView = tracks.filter((t) => t.x > 0 && t.x < W).length;
      view.querySelector('#st-people').textContent = inView;
      view.querySelector('#st-known').textContent = known;
      view.querySelector('#st-unknown').textContent = inView - known;
    };

    const timer = setInterval(step, 1000 / 15);
    return () => { clearInterval(timer); clearInterval(clockTimer); };
  },
};
