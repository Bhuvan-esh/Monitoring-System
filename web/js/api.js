// Data layer. Every page gets its data from here; no other file names a backend address.
// The dashboard and the API have the same address, so the sign-in cookie is sent by itself.
const API_BASE = '/api';

class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status; } // status 0: no answer at all
}

const api = (() => {
  const ROLES = { viewer: 1, approver: 2, admin: 3 };

  // FastAPI gives either a sentence or a list of problems with fields.
  const reason = (body, status) => {
    if (typeof body?.detail === 'string') return body.detail;
    if (Array.isArray(body?.detail)) {
      return body.detail.map((d) => {
        const field = [...(d.loc || [])].reverse().find((x) => typeof x === 'string' && x !== 'body');
        return field ? `${field.replace(/_/g, ' ')}: ${d.msg}` : d.msg;
      }).join('. ');
    }
    return `The server answered with error ${status}.`;
  };

  async function send(method, path, body) {
    const init = { method, cache: 'no-store', headers: {} };
    if (body instanceof FormData) init.body = body;
    else if (body !== undefined) { init.body = JSON.stringify(body); init.headers['Content-Type'] = 'application/json'; }
    let res;
    try { res = await fetch(API_BASE + path, init); } catch { throw new ApiError(0, 'The server does not answer.'); }
    if (res.ok) return res;
    let answer = null;
    try { answer = await res.json(); } catch { /* not JSON */ }
    if (res.status === 401 && path !== '/auth/login') api.onSignedOut();
    throw new ApiError(res.status, reason(answer, res.status));
  }
  const call = async (method, path, body) => {
    const res = await send(method, path, body);
    return res.status === 204 ? null : res.json();
  };
  const get = (path, query = {}) => {
    const q = new URLSearchParams(Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== ''));
    return call('GET', path + (q.size ? `?${q}` : ''));
  };
  // The API gives at most `size` rows at a time. A page must never silently leave rows out.
  const all = async (path, query, size) => {
    const rows = [];
    for (;;) {
      const part = await get(path, { ...query, limit: size, offset: rows.length });
      rows.push(...part);
      if (part.length < size) return rows;
    }
  };

  return {
    // ---------- sign-in ----------
    user: null, // { username, role }
    onSignedOut: () => {},
    can: (role) => !!api.user && ROLES[api.user.role] >= ROLES[role],
    me: async () => (api.user = await get('/auth/me')),
    login: async (username, password) => (api.user = await call('POST', '/auth/login', { username, password })),
    logout: () => call('POST', '/auth/logout'),
    changePassword: (current_password, new_password) => call('POST', '/auth/password', { current_password, new_password }),

    // ---------- figures and settings ----------
    today: () => get('/stats/today'),
    yesterday: () => get('/stats/yesterday'),
    settings: () => get('/settings'),
    saveMovement: (door_line) => call('PUT', '/settings/movement', { mode: 'door_line', door_line }),
    schedule: () => get('/schedule'),
    saveSchedule: (days, special_days) => call('PUT', '/schedule', { days, special_days }),

    // ---------- movement ----------
    events: (query = { day: 'today' }) => all('/events', query, 2000),
    // One event, found through its day, because an alert names only its number and time.
    event: async (id, ts) => (await api.events({ day: ui.dayOf(ts) })).find((e) => e.id === id),
    review: (id, decision) => call('POST', `/events/${id}/review`, decision),
    sessions: (query = { day: 'today' }) => all('/movement-sessions', query, 2000),
    sightings: (day = 'today') => get('/sightings', { day, limit: 2000 }),

    // ---------- alerts and permissions ----------
    alerts: (query) => all('/alerts', query, 500),
    recentAlerts: () => get('/alerts', { limit: 200 }),
    resolveAlert: (id, status, note) => call('POST', `/alerts/${id}/resolve`, { status, note: note || null }),
    permissions: () => all('/permissions', {}, 500),
    addPermission: (permission) => call('POST', '/permissions', permission),
    decidePermission: (id, decision, note) => call('POST', `/permissions/${id}/decision`, { decision, note: note || null }),

    // ---------- people and faces ----------
    people: () => get('/people'),
    addPerson: (person) => call('POST', '/people', person),
    changePerson: (id, changes) => call('PATCH', `/people/${id}`, changes),
    addFaces(id, photos, source) {
      const form = new FormData();
      photos.forEach((f) => form.append('photos', f));
      form.append('source', source);
      return call('POST', `/people/${id}/faces`, form);
    },
    deleteFaces: (id) => call('DELETE', `/people/${id}/faces`),
    checkPhoto(file, personId) {
      const form = new FormData();
      form.append('photo', file);
      if (personId) form.append('person_id', personId);
      return call('POST', '/enrol/check', form);
    },
    captureFrame: async () => (await send('POST', '/camera/snapshot')).blob(),

    // ---------- accounts ----------
    users: () => get('/users'),
    backups: () => get('/backups'),
    addUser: (user) => call('POST', '/users', user),
    changeUser: (id, changes) => call('PATCH', `/users/${id}`, changes),
    setUserPassword: (id, password) => call('POST', `/users/${id}/password`, { password }),

    // ---------- camera and live stream ----------
    // Each camera says how the browser should play it (see js/player.js). An administrator can point this browser
    // at another stream, saved on the Cameras page, for example while trying a stream bridge.
    async cameras() {
      const list = await get('/cameras');
      const override = api.streamOverride();
      if (override && list[0]) Object.assign(list[0], { stream: override, tracks_ws: null, overridden: true });
      return list;
    },
    camera: async () => (await api.cameras())[0],
    streamOverride() {
      try { return JSON.parse(localStorage.getItem('stream_override') || 'null'); } catch { return null; }
    },
    setStreamOverride(source) {
      if (source) localStorage.setItem('stream_override', JSON.stringify(source));
      else localStorage.removeItem('stream_override');
    },
    testCamera: (id) => call('POST', `/cameras/${id}/test`),
    health: (minutes = 180) => get('/camera/health', { minutes }),
  };
})();
