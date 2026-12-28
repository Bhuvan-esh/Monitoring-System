// Directory & enrol – the face gallery of the faculty (build specification 11.3).
window.pages = window.pages || {};

pages.people = {
  title: 'Directory & enrol',
  sub: 'Everyone the system can recognise, and adding new people',

  async render(view) {
    let people = await api.people();
    const admin = api.can('admin');
    const limits = admin ? (await api.settings()).faces : {};

    view.innerHTML = `
      <div class="grid grid-cols-1 ${admin ? 'xl:grid-cols-[1fr_380px]' : ''} gap-4 fade-in">
        <div class="card overflow-hidden self-start">
          <div class="card-head">
            <div><div class="card-title">People <span id="p-count" class="text-stone-400 font-normal"></span></div><div class="card-sub">Face photos on file and consent status</div></div>
            <div class="relative">
              <span class="absolute left-2.5 top-1/2 -translate-y-1/2 text-stone-400">${ui.icon('search')}</span>
              <input id="p-q" class="input !w-56 !pl-8" placeholder="Name, ID or department" />
            </div>
          </div>
          <div class="table-wrap"><table class="data">
            <thead><tr><th>Name</th><th>Department</th><th>Face photos</th><th>Consent</th><th>Status</th><th></th></tr></thead>
            <tbody id="p-body"></tbody>
          </table></div>
        </div>

        ${admin ? `<form id="enrol-form" class="card self-start">
          <div class="card-head"><div><div class="card-title">Add a person</div><div class="card-sub">3 to 6 clear face photos work best</div></div></div>
          <div class="p-5 space-y-4">
            <label class="block text-sm"><span class="font-medium text-stone-700">Faculty ID</span>
              <input name="faculty_id" required maxlength="32" class="input mt-1.5" placeholder="e.g. FAC003" />
              <span class="text-xs text-stone-500">Permanent. It cannot be changed later.</span></label>
            <label class="block text-sm"><span class="font-medium text-stone-700">Full name</span>
              <input name="name" required class="input mt-1.5" placeholder="e.g. Priya Desai" /></label>
            <div class="grid grid-cols-2 gap-3">
              <label class="block text-sm"><span class="font-medium text-stone-700">Department</span>
                <input name="department" maxlength="200" class="input mt-1.5" list="departments" /></label>
              <label class="block text-sm"><span class="font-medium text-stone-700">Designation</span>
                <input name="designation" maxlength="200" class="input mt-1.5" /></label>
              <datalist id="departments"></datalist>
            </div>
            ${pages.people.photoPicker()}
            <label class="flex items-start gap-2.5 text-sm text-stone-600 rounded-lg bg-canvas p-3">
              <input name="consent" type="checkbox" required class="mt-0.5 accent-[#1F8A70]" />
              <span>This person has given written consent for face recognition.</span></label>
            <div id="enrol-msg" class="text-sm"></div>
            <button class="btn btn-primary w-full" type="submit">${ui.icon('plus')} Add person</button>
          </div>
        </form>` : ''}
      </div>`;

    const body = view.querySelector('#p-body');
    const q = view.querySelector('#p-q');
    const STATUS = {
      registered: ['Registered', 'pill-green'], needs_photos: ['Needs photos', 'pill-amber'], needs_consent: ['Needs consent', 'pill-red'], inactive: ['Inactive', 'pill-gray'],
    };
    const draw = () => {
      view.querySelector('#p-count').textContent = `(${people.length})`;
      const t = q.value.trim().toLowerCase();
      body.innerHTML = people.filter((p) => !t || [p.name, p.faculty_id, p.department].some((x) => (x || '').toLowerCase().includes(t))).map((p) => {
        const [text, cls] = STATUS[p.registration_status];
        return `
        <tr>
          <td><div class="flex items-center gap-3">${ui.avatar(p.name)}<div><div class="font-medium text-ink">${ui.esc(p.name)}</div>
            <div class="text-xs text-stone-500"><span class="num">${ui.esc(p.faculty_id)}</span>${p.designation ? ' · ' + ui.esc(p.designation) : ''}</div></div></div></td>
          <td>${ui.esc(p.department || '—')}</td>
          <td class="whitespace-nowrap"><span class="num">${p.templates}</span>
            ${p.active && p.templates < 3 ? '<span class="pill pill-amber ml-1.5">Add more</span>' : ''}</td>
          <td>${p.consent ? `<span class="pill pill-green">${ui.icon('check', 'h-3 w-3')} Given</span>` : '<span class="pill pill-red">Missing</span>'}</td>
          <td><span class="pill ${cls}">${text}</span></td>
          <td class="whitespace-nowrap text-right">${admin ? `<button type="button" class="text-brand-600 font-medium" data-edit="${p.id}">Edit</button>`
            : `<a class="text-brand-600 font-medium" href="#/movement?person=${p.id}">Today</a>`}</td>
        </tr>`;
      }).join('') || `<tr><td colspan="6">${ui.empty(people.length ? 'No one matches' : 'No faculty registered yet')}</td></tr>`;
      const list = view.querySelector('#departments');
      if (list) list.innerHTML = [...new Set(people.map((p) => p.department).filter(Boolean))].map((d) => `<option value="${ui.esc(d)}"></option>`).join('');
    };
    const reload = async () => { people = await api.people(); draw(); };
    q.addEventListener('input', draw);
    draw();

    if (!admin) return;
    body.addEventListener('click', (ev) => {
      const id = ev.target.closest('[data-edit]')?.dataset.edit;
      if (id) pages.people.edit(people.find((p) => p.id === +id), limits, reload);
    });

    const form = view.querySelector('#enrol-form');
    const msg = view.querySelector('#enrol-msg');
    const picker = pages.people.connectPicker(form, limits);
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      const f = form.elements;
      ui.attempt(form.querySelector('[type=submit]'), msg, async () => {
        if (picker.checking()) throw new Error('The photos are still being checked. Try again in a moment.');
        const { good, source } = picker.photos();
        const saved = await api.addPerson({
          faculty_id: f.faculty_id.value, name: f.name.value, department: f.department.value, designation: f.designation.value, consent: f.consent.checked,
        });
        let text = `Added ${saved.name}`;
        try {
          if (good.length) text += pages.people.outcome(await api.addFaces(saved.id, good, source));
          else text += ', without photos. The gate cannot recognise this person yet: add photos with Edit.';
        } catch (err) { text += `, but the photos were not enrolled: ${err.message} Add them with Edit.`; }
        form.reset();
        picker.clear();
        msg.innerHTML = `<span class="text-brand-700">${ui.esc(text)}</span>`;
        await reload();
      });
    });
    return () => picker.clear();
  },

  outcome(result) {
    const refused = result.photos.filter((x) => !x.accepted);
    return ` with ${result.added} photo${result.added === 1 ? '' : 's'}.${refused.length ? ` ${refused.length} refused: ${[...new Set(refused.flatMap((x) => x.problems))].join(' ')}` : ''}`;
  },

  photoPicker: () => `
            <div class="text-sm">
              <span class="font-medium text-stone-700">Face photos</span>
              <label class="mt-1.5 flex flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-stone-300 bg-canvas px-4 py-6 text-center cursor-pointer hover:border-brand-500">
                <span class="h-9 w-9 rounded-full bg-white border border-line grid place-items-center text-stone-500">${ui.icon('plus')}</span>
                <span class="font-medium text-stone-700">Upload photos</span>
                <span class="text-xs text-stone-500">Different lighting if possible · JPG or PNG</span>
                <input data-photos type="file" accept="image/*" multiple class="sr-only" />
              </label>
              <button type="button" data-capture class="btn btn-secondary w-full mt-2">${ui.icon('video')} Capture from camera</button>
            </div>
            <div data-previews class="space-y-2"></div>
            <div data-photo-msg class="text-sm"></div>`,

  // Uploaded photos and pictures from the gate camera, each checked by the server before it can be used.
  // The photos stay in the browser's memory; the server keeps only the face embedding.
  connectPicker(root, limits, personId) {
    const input = root.querySelector('[data-photos]'), previews = root.querySelector('[data-previews]'), msg = root.querySelector('[data-photo-msg]');
    let items = []; // { file, url, source, check, error }
    const checkRow = (label, state, detail = '') => {
      const pill = state === true ? '<span class="pill pill-green">Pass</span>' : state === false ? '<span class="pill pill-red">Fail</span>' : '<span class="pill pill-gray">Checking</span>';
      return `<div class="flex items-center justify-between gap-2"><span>${label}${detail ? ` <span class="text-stone-400">${ui.esc(detail)}</span>` : ''}</span>${pill}</div>`;
    };
    const usable = (it) => it.check && !it.check.problems.length && !it.check.lookalike;
    const draw = () => {
      previews.innerHTML = items.map((it, i) => {
        const c = it.check;
        const faceOk = c && c.faces === 1;
        return `
        <div class="flex gap-3 rounded-lg border border-line p-2">
          <img src="${it.url}" alt="" class="h-16 w-16 object-cover rounded-md shrink-0" />
          <div class="flex-1 min-w-0 space-y-1 text-xs text-stone-600">
            ${it.error ? `<span class="text-red-700">${ui.esc(it.error)}</span>` : `
            ${checkRow('One face found', c && faceOk)}
            ${checkRow('Size & sharpness', c && (faceOk ? c.face_px >= limits.enrol_min_face_px && !c.problems.length : false), c?.face_px ? `${c.face_px}px · ${Math.round(c.sharpness)}` : '')}
            ${checkRow('No look-alike', c && !c.lookalike, c?.lookalike ? `close to ${c.lookalike.name}` : '')}
            ${c?.problems.length ? `<div class="text-red-700">${ui.esc(c.problems.join(' '))}</div>` : ''}`}
          </div>
          <button type="button" data-rm="${i}" class="self-start text-stone-400 hover:text-stone-700 px-1" title="Remove">✕</button>
        </div>`;
      }).join('');
      previews.querySelectorAll('[data-rm]').forEach((b) => b.addEventListener('click', () => {
        URL.revokeObjectURL(items.splice(+b.dataset.rm, 1)[0].url);
        draw();
      }));
    };
    const add = async (files, source) => {
      const mine = files.map((file) => ({ file, url: URL.createObjectURL(file), source, check: null, error: '' }));
      items.push(...mine);
      draw();
      for (const it of mine) { // one after the other: each check keeps the vision worker busy
        try { it.check = await api.checkPhoto(it.file, personId); } catch (err) { it.error = err.message; }
        draw();
      }
    };
    input.addEventListener('change', () => { add([...input.files], 'upload'); input.value = ''; });
    const capture = root.querySelector('[data-capture]');
    capture.addEventListener('click', () => ui.attempt(capture, msg, async () => {
      const blob = await api.captureFrame();
      add([new File([blob], `capture-${Date.now()}.jpg`, { type: 'image/jpeg' })], 'camera');
    }));
    return {
      checking: () => items.some((it) => !it.check && !it.error),
      photos: () => {
        const good = items.filter(usable);
        return { good: good.map((it) => it.file), source: good.length && good.every((it) => it.source === 'camera') ? 'camera' : 'upload' };
      },
      clear: () => { items.forEach((it) => URL.revokeObjectURL(it.url)); items = []; draw(); },
    };
  },

  // Everything about one person that an administrator can change. The faculty ID is permanent.
  edit(p, limits, reload) {
    ui.dialog(`${p.name} · ${p.faculty_id}`, `
      <form id="e-form" class="space-y-4 text-sm">
        <label class="block"><span class="font-medium text-stone-700">Full name</span><input name="name" required maxlength="200" class="input mt-1.5" value="${ui.esc(p.name)}" /></label>
        <div class="grid grid-cols-2 gap-3">
          <label class="block"><span class="font-medium text-stone-700">Department</span><input name="department" maxlength="200" class="input mt-1.5" value="${ui.esc(p.department || '')}" /></label>
          <label class="block"><span class="font-medium text-stone-700">Designation</span><input name="designation" maxlength="200" class="input mt-1.5" value="${ui.esc(p.designation || '')}" /></label>
        </div>
        <label class="flex items-start gap-2.5"><input name="active" type="checkbox" class="mt-0.5 accent-[#1F8A70]" ${p.active ? 'checked' : ''} />
          <span>Active. The gate names only active people; past records stay.</span></label>
        <label class="flex items-start gap-2.5"><input name="consent" type="checkbox" class="mt-0.5 accent-[#1F8A70]" ${p.consent ? 'checked' : ''} />
          <span>Written consent for face recognition is on file. Without it the gate does not name this person.</span></label>
        <div id="e-msg"></div>
        <div class="flex justify-between gap-2"><a href="#/movement?person=${p.id}" data-close class="btn btn-secondary">Today's movements</a>
          <button class="btn btn-primary" type="submit">Save</button></div>
      </form>
      <div class="mt-6 pt-5 border-t border-stone-100 space-y-4">
        <div class="text-sm"><span class="font-medium">Face data:</span> ${p.templates} photo${p.templates === 1 ? '' : 's'} enrolled, at most ${limits.max_templates}</div>
        ${p.active && p.consent ? `<div id="e-photos" class="space-y-3">${pages.people.photoPicker()}
          <button type="button" id="e-add" class="btn btn-secondary w-full">Enrol these photos</button></div>` : '<p class="text-xs text-stone-500">Photos can be added once this person is active and has given consent.</p>'}
        <div id="f-msg" class="text-sm"></div>
        ${p.templates ? '<button type="button" id="e-delete" class="btn btn-danger">Delete all face data</button>' : ''}
      </div>`, (el, close) => {
      const form = el.querySelector('#e-form'), fmsg = el.querySelector('#f-msg'), f = form.elements;
      form.addEventListener('submit', (ev) => {
        ev.preventDefault();
        ui.attempt(form.querySelector('[type=submit]'), el.querySelector('#e-msg'), async () => {
          await api.changePerson(p.id, { name: f.name.value, department: f.department.value || null, designation: f.designation.value || null, active: f.active.checked, consent: f.consent.checked });
          close();
          await reload();
        });
      });
      const area = el.querySelector('#e-photos');
      if (area) {
        const picker = pages.people.connectPicker(area, limits, p.id);
        el.addEventListener('close', () => picker.clear());
        const add = el.querySelector('#e-add');
        add.addEventListener('click', () => ui.attempt(add, fmsg, async () => {
          if (picker.checking()) throw new Error('The photos are still being checked. Try again in a moment.');
          const { good, source } = picker.photos();
          if (!good.length) throw new Error('Add at least one photo that passes the checks.');
          const result = await api.addFaces(p.id, good, source);
          picker.clear();
          fmsg.innerHTML = `<span class="text-brand-700">Saved${ui.esc(pages.people.outcome(result))}</span>`;
          await reload();
        }));
      }
      el.querySelector('#e-delete')?.addEventListener('click', () => ui.confirm('Delete all face data?',
        `The ${p.templates} enrolled photos of ${ui.esc(p.name)} are deleted for good. The gate can no longer recognise them. Their records stay.`, 'Delete face data', async () => {
          await api.deleteFaces(p.id);
          close();
          await reload();
        }, true));
    });
  },
};
