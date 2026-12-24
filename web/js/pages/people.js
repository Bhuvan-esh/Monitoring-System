// Directory & enrol – the face gallery (architecture §6, PRD §6).
window.pages = window.pages || {};

pages.people = {
  title: 'Directory & enrol',
  sub: 'Everyone the system can recognise, and adding new people',

  async render(view) {
    const people = await api.people();

    view.innerHTML = `
      <div class="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-4 fade-in">
        <div class="card overflow-hidden self-start">
          <div class="card-head">
            <div><div class="card-title">People <span id="p-count" class="text-stone-400 font-normal"></span></div><div class="card-sub">Face photos on file and consent status</div></div>
            <div class="relative">
              <span class="absolute left-2.5 top-1/2 -translate-y-1/2 text-stone-400">${ui.icon('search')}</span>
              <input id="p-q" class="input !w-56 !pl-8" placeholder="Search people" />
            </div>
          </div>
          <table class="data">
            <thead><tr><th>Name</th><th>Role</th><th>Group</th><th>Face photos</th><th>Consent</th><th>Added</th></tr></thead>
            <tbody id="p-body"></tbody>
          </table>
        </div>

        <form id="enrol-form" class="card self-start">
          <div class="card-head"><div><div class="card-title">Add a person</div><div class="card-sub">3–6 clear face photos work best</div></div></div>
          <div class="p-5 space-y-4">
            <label class="block text-sm"><span class="font-medium text-stone-700">Full name</span>
              <input name="name" required class="input mt-1.5" placeholder="e.g. Priya Desai" /></label>
            <div class="grid grid-cols-2 gap-3">
              <label class="block text-sm"><span class="font-medium text-stone-700">Role</span>
                <select name="role" class="input mt-1.5"><option value="student">Student</option><option value="teacher">Teacher</option></select></label>
              <label class="block text-sm"><span class="font-medium text-stone-700">Group</span>
                <input name="group" class="input mt-1.5" value="CSE-A" /></label>
            </div>
            <div class="text-sm">
              <span class="font-medium text-stone-700">Face photos</span>
              <label class="mt-1.5 flex flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-stone-300 bg-canvas px-4 py-6 text-center cursor-pointer hover:border-brand-500">
                <span class="h-9 w-9 rounded-full bg-white border border-line grid place-items-center text-stone-500">${ui.icon('plus')}</span>
                <span class="font-medium text-stone-700">Upload photos</span>
                <span class="text-xs text-stone-500">Different lighting if possible · JPG or PNG</span>
                <input id="photos" name="photos" type="file" accept="image/*" multiple class="sr-only" />
              </label>
              <button type="button" id="capture-btn" class="btn btn-secondary w-full mt-2">${ui.icon('video')} Capture from camera</button>
            </div>
            <div id="previews" class="space-y-2"></div>
            <label class="flex items-start gap-2.5 text-sm text-stone-600 rounded-lg bg-canvas p-3">
              <input name="consent" type="checkbox" required class="mt-0.5 accent-[#1F8A70]" />
              <span>This person has given written consent for face recognition.</span></label>
            <div id="enrol-msg" class="text-sm"></div>
            <button class="btn btn-primary w-full" type="submit">${ui.icon('plus')} Add person</button>
          </div>
        </form>
      </div>`;

    const body = view.querySelector('#p-body');
    const q = view.querySelector('#p-q');
    const draw = () => {
      view.querySelector('#p-count').textContent = `(${people.length})`;
      const t = q.value.trim().toLowerCase();
      body.innerHTML = people.filter((p) => !t || p.name.toLowerCase().includes(t)).map((p) => `
        <tr>
          <td><div class="flex items-center gap-3">${ui.avatar(p.name)}<span class="font-medium text-ink">${ui.esc(p.name)}</span></div></td>
          <td>${p.role === 'teacher' ? '<span class="pill pill-violet">Teacher</span>' : '<span class="pill pill-gray">Student</span>'}</td>
          <td>${ui.esc(p.group)}</td>
          <td><span class="num">${p.templates}</span>
            ${p.templates < 3 ? '<span class="pill pill-amber ml-1.5">Add more</span>' : ''}</td>
          <td>${p.consent ? `<span class="pill pill-green">${ui.icon('check', 'h-3 w-3')} Given</span>` : '<span class="pill pill-red">Missing</span>'}</td>
          <td class="num text-stone-500">${new Date(p.enrolled_at).toLocaleDateString([], { day: 'numeric', month: 'short' })}</td>
        </tr>`).join('') || `<tr><td colspan="6">${ui.empty('No one matches')}</td></tr>`;
    };
    q.addEventListener('input', draw);
    draw();

    // Photos to enrol: uploaded files plus frames captured from the camera, each with its checks.
    const photos = view.querySelector('#photos');
    const previews = view.querySelector('#previews');
    const msg = view.querySelector('#enrol-msg');
    let items = []; // { file, url, source, check }

    const checkRow = (label, state, detail = '') => {
      const pill = state === true ? '<span class="pill pill-green">Pass</span>'
        : state === false ? '<span class="pill pill-red">Fail</span>'
          : '<span class="pill pill-gray">Pending</span>';
      return `<div class="flex items-center justify-between gap-2"><span>${label}${detail ? ` <span class="text-stone-400">${ui.esc(detail)}</span>` : ''}</span>${pill}</div>`;
    };
    const drawPreviews = () => {
      previews.innerHTML = items.map((it, i) => {
        const c = it.check;
        return `
        <div class="flex gap-3 rounded-lg border border-line p-2">
          <img src="${it.url}" class="h-16 w-16 object-cover rounded-md shrink-0" />
          <div class="flex-1 min-w-0 space-y-1 text-xs text-stone-600">
            ${checkRow('Face found', c?.face_found)}
            ${checkRow('Size & sharpness', c ? c.face_px >= 60 && c.sharpness >= 80 : undefined, c ? `${c.face_px}px · ${c.sharpness}` : '')}
            ${checkRow('No look-alike', c ? !c.lookalike : undefined, c?.lookalike ? `close to ${c.lookalike.name}` : '')}
          </div>
          <button type="button" data-rm="${i}" class="self-start text-stone-400 hover:text-stone-700 px-1" title="Remove">✕</button>
        </div>`;
      }).join('') + (items.length && !items.some((it) => it.check)
        ? '<p class="text-xs text-stone-400">Checks run on the server once the backend is connected.</p>' : '');
      previews.querySelectorAll('[data-rm]').forEach((b) => b.addEventListener('click', () => {
        items.splice(+b.dataset.rm, 1); drawPreviews();
      }));
    };
    const addFiles = async (files, source) => {
      for (const file of files) {
        const it = { file, url: URL.createObjectURL(file), source, check: null };
        items.push(it);
        api.checkPhoto(file).then((c) => { it.check = c; drawPreviews(); }).catch(() => {});
      }
      drawPreviews();
    };
    photos.addEventListener('change', () => { addFiles([...photos.files], 'upload'); photos.value = ''; });
    view.querySelector('#capture-btn').addEventListener('click', async () => {
      try {
        const blob = await api.captureFrame();
        if (!blob) {
          msg.innerHTML = '<span class="text-amber-700">The camera is not connected yet. Capture works once the backend is running.</span>';
          return;
        }
        addFiles([new File([blob], `capture-${Date.now()}.jpg`, { type: blob.type || 'image/jpeg' })], 'camera');
        msg.innerHTML = '';
      } catch (err) {
        msg.innerHTML = `<span class="text-red-700">Capture failed: ${ui.esc(err.message)}</span>`;
      }
    });

    const form = view.querySelector('#enrol-form');
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const files = items.filter((it) => !it.check || (it.check.face_found && !it.check.lookalike)).map((it) => it.file);
      if (files.length < 1) {
        msg.innerHTML = '<span class="text-amber-700">Add at least one photo that passes the checks.</span>';
        return;
      }
      const person = { name: fd.get('name').trim(), role: fd.get('role'), group: fd.get('group').trim(), consent: true };
      try {
        const saved = await api.addPerson(person, files);
        people.push(saved);
        form.reset(); items = []; drawPreviews();
        msg.innerHTML = `<span class="text-brand-700">Added ${ui.esc(saved.name)}${api.isMock ? ' (demo: not kept after reload)' : ''}.</span>`;
        draw();
      } catch (err) {
        msg.innerHTML = `<span class="text-red-700">Could not add: ${ui.esc(err.message)}</span>`;
      }
    });
  },
};
