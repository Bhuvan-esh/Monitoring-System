// Data layer. Every page gets its data from here, never from MOCK directly.
// When the FastAPI backend is ready, set API_BASE and each call switches to fetch().
const API_BASE = null; // e.g. 'http://127.0.0.1:8000/api'

const api = (() => {
  const useMock = !API_BASE;
  const delay = (v) => new Promise((r) => setTimeout(() => r(structuredClone(v)), 120));
  const get = async (path) => {
    const res = await fetch(API_BASE + path);
    if (!res.ok) throw new Error(`${res.status} ${path}`);
    return res.json();
  };

  return {
    isMock: useMock,

    // ---------- cameras and live streams ----------
    // Each camera says how the browser should play it (see js/player.js). A stream override,
    // saved on the Cameras page, lets you point the dashboard at a stream bridge (MediaMTX,
    // go2rtc, ...) before the FastAPI backend exists.
    async cameras() {
      const list = useMock ? await delay(MOCK.cameras) : await get('/cameras');
      const override = api.streamOverride();
      if (override && list[0]) {
        list[0].stream = override;
        list[0].tracks_ws = override.tracks_ws || list[0].tracks_ws || null;
        list[0].overridden = true;
      }
      return list;
    },
    async camera() { return (await api.cameras())[0]; },
    streamOverride() {
      try { return JSON.parse(localStorage.getItem('stream_override') || 'null'); } catch { return null; }
    },
    setStreamOverride(source) {
      if (source) localStorage.setItem('stream_override', JSON.stringify(source));
      else localStorage.removeItem('stream_override');
    },
    // Server-side check: can the backend open the camera's RTSP stream?
    async testCamera(id) {
      if (useMock) return { ok: false, reason: 'No backend yet. The backend reads CAMERA_RTSP_URL from .env and tests it.' };
      const res = await fetch(`${API_BASE}/cameras/${id}/test`, { method: 'POST' });
      if (!res.ok) throw new Error(`${res.status} /cameras/${id}/test`);
      return res.json(); // { ok, reason?, width?, height?, fps?, codec? }
    },

    health: () => (useMock ? delay(MOCK.health) : get('/camera/health?minutes=180')),
    events: () => (useMock ? delay(MOCK.events) : get('/events?day=today')),
    sightings: () => (useMock ? delay(MOCK.sightings) : get('/sightings?day=today')),
    people: () => (useMock ? delay(MOCK.people) : get('/people')),
    settings: () => (useMock ? delay(MOCK.settings) : get('/settings')),
    sessions: () => (useMock ? delay(MOCK.sessions) : get('/sessions?day=today')),
    // The session running now, else the most recent one.
    async session() {
      const list = await api.sessions();
      const now = Date.now();
      return list.find((s) => new Date(s.starts_at) <= now && now <= new Date(s.ends_at))
        || list.filter((s) => new Date(s.starts_at) <= now).pop() || list[0];
    },
    yesterday: () => (useMock ? delay(MOCK.yesterday) : get('/stats/yesterday')),

    // Entry/exit mode and door line (architecture §12). Saved to settings by the backend.
    async saveMovement(movement) {
      if (useMock) { Object.assign(MOCK.settings.movement, movement); return delay(MOCK.settings.movement); }
      const res = await fetch(API_BASE + '/settings/movement', {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(movement),
      });
      if (!res.ok) throw new Error(`${res.status} /settings/movement`);
      return res.json();
    },

    // Enrolment helpers (architecture §7 step 3).
    async captureFrame() {
      if (useMock) return null; // no camera yet
      const res = await fetch(API_BASE + '/camera/snapshot', { method: 'POST' });
      if (!res.ok) throw new Error(`${res.status} /camera/snapshot`);
      return res.blob();
    },
    async checkPhoto(file) {
      if (useMock) return null; // quality + look-alike checks run on the server
      const form = new FormData();
      form.append('photo', file);
      const res = await fetch(API_BASE + '/enrol/check', { method: 'POST', body: form });
      if (!res.ok) throw new Error(`${res.status} /enrol/check`);
      return res.json(); // { face_found, face_px, sharpness, lookalike: {name, score} | null }
    },

    async addPerson(person, photos) {
      if (useMock) {
        const p = {
          ...person,
          id: Math.max(...MOCK.people.map((x) => x.id)) + 1,
          templates: photos.length,
          enrolled_at: new Date().toISOString(),
        };
        MOCK.people.push(p);
        return delay(p);
      }
      const form = new FormData();
      Object.entries(person).forEach(([k, v]) => form.append(k, v));
      photos.forEach((f) => form.append('photos', f));
      const res = await fetch(API_BASE + '/people', { method: 'POST', body: form });
      if (!res.ok) throw new Error(`${res.status} /people`);
      return res.json();
    },
  };
})();
