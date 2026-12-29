// Stream player. Browsers cannot play RTSP, so the backend turns the camera's RTSP stream into
// one of these browser formats, and the camera config says which one to use:
//
//   { type: 'mjpeg',  url: '/api/live/1.mjpg' }                 the analysed pictures, from the vision worker
//   { type: 'hls',    url: 'http://127.0.0.1:8888/cam1/index.m3u8' }   e.g. MediaMTX / go2rtc, 2-6 s delay
//   { type: 'webrtc', url: 'http://127.0.0.1:8889/cam1/whep' }        WHEP (MediaMTX / go2rtc), < 1 s delay
//
// Changing camera or format later is a config change, not a dashboard change.
const Player = (() => {
  const HLS_JS = 'vendor/hls.light.min.js';
  let hlsLoading = null;
  const loadHlsJs = () => hlsLoading || (hlsLoading = new Promise((resolve, reject) => {
    const s = document.createElement('script');
    s.src = HLS_JS; s.onload = () => resolve(window.Hls); s.onerror = () => reject(new Error('could not load hls.js'));
    document.head.appendChild(s);
  }));

  // Reads multipart JPEGs one by one. Each part must carry a Content-Length.
  async function readMjpeg(url, signal, onPicture) {
    let res;
    try { res = await fetch(url, { signal, cache: 'no-store' }); } catch (err) {
      throw signal.aborted ? err : new Error('MJPEG stream not reachable');
    }
    if (!res.ok) {
      const text = await res.text();
      let reason = text;
      try { reason = JSON.parse(text).detail; } catch { /* plain text, as scripts/live_view.py sends */ }
      throw new Error(String(reason).slice(0, 300) || `MJPEG ${res.status}`);
    }
    const reader = res.body.getReader();
    let buf = new Uint8Array(0);
    const headerEnd = () => {
      for (let i = 0; i + 3 < buf.length; i++) if (buf[i] === 13 && buf[i + 1] === 10 && buf[i + 2] === 13 && buf[i + 3] === 10) return i + 4;
      return -1;
    };
    let need = 0; // bytes of the current picture, 0 while reading its header
    for (;;) {
      const { done, value } = await reader.read();
      if (done) return;
      const joined = new Uint8Array(buf.length + value.length);
      joined.set(buf); joined.set(value, buf.length); buf = joined;
      for (;;) {
        if (!need) {
          const end = headerEnd();
          if (end < 0) break;
          need = +(/content-length:\s*(\d+)/i.exec(new TextDecoder().decode(buf.subarray(0, end)))?.[1] || 0);
          if (!need || need > 2e7) throw new Error('not a picture stream');
          buf = buf.slice(end);
        }
        if (buf.length < need) break;
        onPicture(new Blob([buf.subarray(0, need)], { type: 'image/jpeg' }));
        buf = buf.slice(need); need = 0;
      }
    }
  }

  /**
   * Mount a stream into `container`.
   * onStatus(state, detail) gets 'connecting' | 'playing' | 'error'.
   * Returns { el, destroy() }. Retries automatically after an error.
   */
  function mount(container, source, onStatus = () => {}) {
    let destroyed = false;
    let cleanup = () => {};
    let retryTimer = null;
    let el = null;
    let attempt = 0; // each start() gets a number; errors from older attempts are ignored

    const fail = (err, from) => {
      if (destroyed || from !== attempt) return;
      attempt++; // stale handlers (e.g. onerror fired by cleanup) now do nothing
      onStatus('error', err?.message || String(err));
      const c = cleanup; cleanup = () => {}; c();
      clearTimeout(retryTimer);
      retryTimer = setTimeout(start, 5000); // camera or bridge may come back
    };

    const media = (tag) => {
      container.querySelector('[data-player]')?.remove();
      el = document.createElement(tag);
      el.dataset.player = '1';
      el.className = 'w-full aspect-video object-contain bg-stone-900 block';
      if (tag === 'video') { el.muted = true; el.autoplay = true; el.playsInline = true; }
      container.prepend(el);
      return el;
    };

    async function start() {
      if (destroyed) return;
      const my = attempt;
      onStatus('connecting');
      try {
        if (source.type === 'mjpeg') {
          const img = media('img');
          img.alt = 'Live camera';
          img.style.visibility = 'hidden'; // no broken-image icon while connecting
          const abort = new AbortController();
          let shown = null, watchdog = null;
          cleanup = () => { clearTimeout(watchdog); abort.abort(); img.onload = null; if (shown) URL.revokeObjectURL(shown); };
          // A plain <img> keeps the last picture when the stream stops, and would still look live.
          const alive = (ms) => { clearTimeout(watchdog); watchdog = setTimeout(() => fail(new Error('no new picture from the camera'), my), ms); };
          alive(30000);
          img.onload = () => { img.style.visibility = ''; onStatus('playing'); img.onload = null; };
          await readMjpeg(source.url, abort.signal, (jpeg) => {
            if (destroyed || my !== attempt) return;
            alive(8000);
            const old = shown;
            shown = URL.createObjectURL(jpeg);
            img.src = shown;
            if (old) URL.revokeObjectURL(old);
          });
          throw new Error('the picture stopped');
        } else if (source.type === 'hls') {
          const video = media('video');
          video.onplaying = () => onStatus('playing');
          if (video.canPlayType('application/vnd.apple.mpegurl')) {
            video.onerror = () => fail(new Error('HLS stream not reachable'), my);
            cleanup = () => { video.onerror = null; video.removeAttribute('src'); video.load(); };
            video.src = source.url; // Safari plays HLS natively
          } else {
            const Hls = await loadHlsJs();
            if (my !== attempt || destroyed) return;
            const hls = new Hls({ liveSyncDurationCount: 2 });
            cleanup = () => hls.destroy();
            hls.on(Hls.Events.ERROR, (_, d) => { if (d.fatal) fail(new Error('HLS: ' + d.details), my); });
            hls.loadSource(source.url);
            hls.attachMedia(video);
          }
        } else if (source.type === 'webrtc') {
          const video = media('video');
          video.onplaying = () => onStatus('playing');
          const pc = new RTCPeerConnection({ iceServers: source.iceServers || [] });
          cleanup = () => { pc.onconnectionstatechange = null; pc.close(); video.srcObject = null; };
          pc.addTransceiver('video', { direction: 'recvonly' });
          pc.addTransceiver('audio', { direction: 'recvonly' });
          pc.ontrack = (ev) => { video.srcObject = ev.streams[0]; };
          pc.onconnectionstatechange = () => {
            if (['failed', 'disconnected'].includes(pc.connectionState)) fail(new Error('WebRTC ' + pc.connectionState), my);
          };
          await pc.setLocalDescription(await pc.createOffer());
          const res = await fetch(source.url, {
            method: 'POST', headers: { 'Content-Type': 'application/sdp' }, body: pc.localDescription.sdp,
          });
          if (!res.ok) throw new Error(`WHEP ${res.status}`);
          await pc.setRemoteDescription({ type: 'answer', sdp: await res.text() });
        } else {
          throw new Error(`unknown stream type "${source.type}"`);
        }
      } catch (err) {
        fail(err, my);
      }
    }

    start();
    return {
      get el() { return el; },
      destroy() {
        destroyed = true;
        clearTimeout(retryTimer);
        cleanup();
        el?.remove();
      },
    };
  }

  // The people in the live picture. The backend pushes JSON frames over a WebSocket:
  //   { w: 1920, h: 1080, light: 'BRIGHT', tracks: [{ id, x, y, w, h, name|null, score, unrecognised }] }
  function tracks(url, onFrame, onStatus = () => {}) {
    let ws = null, closed = false, timer = null;
    const connect = () => {
      if (closed) return;
      ws = new WebSocket(new URL(url, location.href.replace(/^http/, 'ws')));
      ws.onopen = () => onStatus('open');
      ws.onmessage = (ev) => { try { onFrame(JSON.parse(ev.data)); } catch { /* ignore bad frame */ } };
      ws.onclose = () => { if (closed) return; onStatus('closed'); timer = setTimeout(connect, 3000); };
    };
    connect();
    return () => { closed = true; clearTimeout(timer); ws?.close(); };
  }

  return { mount, tracks };
})();
