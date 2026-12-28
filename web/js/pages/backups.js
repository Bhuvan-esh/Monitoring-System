// Settings, part 3: were the nightly backups made? Making and restoring them happens on the server only.
async function drawBackups(box) {
  const runs = await api.backups();
  const last = runs.find((r) => r.ok);
  const failed = runs[0] && !runs[0].ok ? runs[0] : null;
  const size = (bytes) => bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : bytes >= 1e6 ? `${(bytes / 1e6).toFixed(1)} MB` : `${Math.ceil(bytes / 1e3)} kB`;
  const old = last && Date.now() - new Date(last.at) > 36 * 3600 * 1000;
  box.innerHTML = `
    <div class="card">
      <div class="card-head"><div><div class="card-title">Backups</div>
        <div class="card-sub">Made every night on the server in the production setup, encrypted, and checked by restoring them.</div></div>
        ${last ? `<span class="pill ${old || failed ? 'pill-red' : 'pill-green'}">${old ? 'Too old' : failed ? 'Last one failed' : 'Up to date'}</span>`
          : '<span class="pill pill-gray">None yet</span>'}</div>
      <div class="px-5 py-3 text-sm text-stone-600">
        ${last ? `Last good backup: <span class="font-medium text-ink">${ui.esc(ui.when(last.at))}</span>, ${size(last.bytes)}${last.detail ? ` (${ui.esc(last.detail)})` : ''}`
          : 'No backup has been made yet.'}
        ${failed ? `<div class="mt-1 text-red-700">${ui.esc(ui.when(failed.at))}: ${ui.esc(failed.detail || 'The backup failed.')}</div>` : ''}
      </div>
    </div>`;
}
