// Mock data shaped like the planned API responses (see docs/architecture.md §6, §8, §12).
// Deterministic per day so the page looks the same on reload.
window.MOCK = (() => {
  function mulberry32(a) {
    return function () {
      a |= 0; a = (a + 0x6d2b79f5) | 0;
      let t = Math.imul(a ^ (a >>> 15), 1 | a);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  const today = new Date();
  const rand = mulberry32(today.getFullYear() * 1000 + today.getMonth() * 40 + today.getDate());
  const between = (a, b) => a + rand() * (b - a);
  const pick = (arr) => arr[Math.floor(rand() * arr.length)];
  const MIN = 60 * 1000;

  const now = Date.now();
  const dayStart = now - 6 * 60 * MIN; // pretend the day started 6 h ago

  const people = [
    { id: 1, name: 'Aarav Sharma', role: 'student', group: 'CSE-A', consent: true, templates: 5 },
    { id: 2, name: 'Diya Patel', role: 'student', group: 'CSE-A', consent: true, templates: 4 },
    { id: 3, name: 'Rohan Mehta', role: 'student', group: 'CSE-A', consent: true, templates: 6 },
    { id: 4, name: 'Ananya Iyer', role: 'student', group: 'CSE-A', consent: true, templates: 3 },
    { id: 5, name: 'Kabir Singh', role: 'student', group: 'CSE-A', consent: true, templates: 5 },
    { id: 6, name: 'Meera Nair', role: 'student', group: 'CSE-A', consent: true, templates: 4 },
    { id: 7, name: 'Vikram Rao', role: 'student', group: 'CSE-A', consent: true, templates: 2 },
    { id: 8, name: 'Prof. S. Kulkarni', role: 'teacher', group: 'CSE-A', consent: true, templates: 6 },
  ].map((p) => ({ ...p, enrolled_at: new Date(now - between(1, 3) * 24 * 60 * MIN).toISOString() }));

  const lightAt = (t) => {
    const m = (t - dayStart) / MIN;
    if (m > 250 && m < 262) return 'DARK'; // lights off for a projector slot
    if (m > 220 && m < 300) return 'DIM';
    return 'BRIGHT';
  };

  // ---- movement events (IN / OUT) ----
  let eventId = 1;
  let trackId = 100;
  const events = [];
  const pushEvent = (t, direction, person, score) => {
    if (t > now) return;
    events.push({
      id: eventId++,
      ts: new Date(t).toISOString(),
      direction,
      person_id: person ? person.id : null,
      person_name: person ? person.name : null,
      score: person ? +score.toFixed(2) : null,
      track_id: trackId++,
      light: lightAt(t),
      snapshot: null, // path on disk once the backend exists
    });
  };

  for (const p of people) {
    if (p.id === 7) continue; // one person not seen today, so the demo shows that state
    const firstIn = dayStart + between(5, 45) * MIN;
    pushEvent(firstIn, 'IN', p, between(0.58, 0.86));
    if (rand() < 0.5) {
      const out = dayStart + between(110, 130) * MIN;
      pushEvent(out, 'OUT', p, between(0.55, 0.8));
      pushEvent(out + between(8, 25) * MIN, 'IN', p, between(0.55, 0.8));
    }
    if (rand() < 0.35) pushEvent(dayStart + between(260, 340) * MIN, 'OUT', p, between(0.55, 0.85));
  }
  for (let i = 0; i < 3; i++) {
    const t = dayStart + between(20, 330) * MIN;
    pushEvent(t, pick(['IN', 'OUT']), null, 0);
  }
  events.sort((a, b) => b.ts.localeCompare(a.ts));

  // ---- sightings (best crop per track per window) ----
  const sightings = [];
  let sid = 1;
  for (let t = dayStart + 15 * MIN; t < now; t += between(4, 9) * MIN) {
    const unknown = rand() < 0.15;
    const p = unknown ? null : pick(people);
    const light = lightAt(t);
    if (light === 'DARK') continue; // face recognition not trusted in the dark
    sightings.push({
      id: sid++,
      ts: new Date(t).toISOString(),
      person_id: p ? p.id : null,
      person_name: p ? p.name : null,
      score: unknown ? +between(0.18, 0.39).toFixed(2) : +between(0.45, 0.88).toFixed(2),
      track_id: 100 + Math.floor(rand() * 40),
      light,
      face_px: Math.round(between(64, 180)),
      sharpness: Math.round(between(60, 260)),
      crop: null,
    });
  }
  sightings.sort((a, b) => b.ts.localeCompare(a.ts));

  // ---- camera health, one row per minute ----
  const health = [];
  const startMin = Math.floor((now - 180 * MIN) / MIN) * MIN;
  for (let t = startMin; t <= now; t += MIN) {
    const light = lightAt(t);
    const m = (t - startMin) / MIN;
    const fault = m > 40 && m < 45; // short stream drop
    const fps = 15;
    const bad = fault ? Math.round(between(40, 60) * fps) : Math.round(between(0, 4));
    health.push({
      ts: new Date(t).toISOString(),
      status: fault ? 'fault' : light === 'DARK' ? 'dark' : 'ok',
      light,
      frames_ok: fault ? Math.round(between(0, 200)) : 60 * fps - bad,
      frames_bad: bad,
    });
  }

  // Shape of GET /api/cameras. The real RTSP URL never reaches the browser, only a masked copy.
  const cameras = [{
    id: 1,
    name: 'Camera 01',
    room: 'Room 101',
    brand: 'CP Plus',
    resolution: '1920×1080',
    fps: 15,
    transport: 'RTSP over TCP',
    rtsp_masked: 'rtsp://••••:••••@<camera-ip>:554/',
    status: 'not_connected', // online | offline | not_connected
    // How the browser plays it. 'simulated' until the backend or a stream bridge exists.
    stream: { type: 'simulated' },
    // WebSocket with live boxes, for HLS/WebRTC where boxes are not drawn into the picture.
    tracks_ws: null,
  }];
  const camera = cameras[0];

  // Mirrors config/settings.yaml (no secrets).
  const settings = {
    capture: { process_fps: 5, transport: 'tcp' },
    live: { stream: 'sub', playback: 'simulated' },
    light: { bright_min: 110, dark_max: 45, contrast_min: 18 },
    detect: { model: 'Ultralytics YOLO (size TBD)', person_conf: 0.45, person_conf_dim: 0.35 },
    faces: {
      detector: 'SCRFD det_10g',
      embedder: 'ArcFace w600k_r50 (512-d)',
      min_face_px: 60,
      min_face_px_dim: 80,
      min_sharpness: 80,
      min_sharpness_dim: 50,
      select_window_s: 60,
      match_threshold: 0.42,
    },
    movement: { mode: 'frame_edge', edge_margin_px: 40, exit_grace_s: 20, min_track_frames: 8 },
  };

  // Today's timetable for this room (a session = one lecture slot).
  const mkSession = (id, title, teacher, fromMin, toMin) => ({
    id, title, teacher, group: 'CSE-A', room: 'Room 101',
    starts_at: new Date(dayStart + fromMin * MIN).toISOString(),
    ends_at: new Date(dayStart + toMin * MIN).toISOString(),
  });
  const sessions = [
    mkSession(1, 'Data Structures', 'Prof. S. Kulkarni', 15, 115),
    mkSession(2, 'Operating Systems', 'Prof. S. Kulkarni', 130, 235),
    mkSession(3, 'Database Systems', 'Prof. S. Kulkarni', 250, 380),
  ];

  // Comparison figures for the KPI deltas (yesterday, same time).
  const yesterday = { people_seen: 6, uptime_pct: 88 };

  return { people, events, sightings, health, camera, cameras, settings, sessions, yesterday };
})();
