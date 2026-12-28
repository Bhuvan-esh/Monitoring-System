// Sign in. Shown instead of the whole dashboard until somebody is signed in.
window.pages = window.pages || {};

pages.login = {
  title: 'Sign in',
  render(view, done) {
    view.innerHTML = `
      <div class="h-full grid place-items-center p-6">
        <div class="w-full max-w-sm fade-in">
          <div class="mb-6 flex items-center gap-3">
            <div class="h-10 w-10 rounded-lg bg-ink text-white grid place-items-center">${ui.icon('video', 'h-5 w-5')}</div>
            <div class="leading-tight"><div class="text-lg font-semibold tracking-tight">Faculty Movement</div>
              <div class="text-sm text-stone-500">Gate monitoring</div></div>
          </div>
          <form class="card p-6 space-y-4 text-sm">
            <label class="block"><span class="font-medium text-stone-700">Username</span>
              <input name="username" autocomplete="username" autocapitalize="none" required maxlength="100" class="input mt-1.5" /></label>
            <label class="block"><span class="font-medium text-stone-700">Password</span>
              <input name="password" type="password" autocomplete="current-password" required maxlength="256" class="input mt-1.5" /></label>
            <div id="login-msg" role="alert" class="text-red-700"></div>
            <button class="btn btn-primary w-full" type="submit">Sign in</button>
          </form>
          <p class="mt-4 text-xs text-stone-500">Accounts are made by an administrator.</p>
        </div>
      </div>`;
    const form = view.querySelector('form'), msg = view.querySelector('#login-msg');
    form.elements.username.focus();
    form.addEventListener('submit', (e) => {
      e.preventDefault();
      ui.attempt(form.querySelector('button'), msg, async () => {
        await api.login(form.elements.username.value, form.elements.password.value);
        await done();
      });
    });
  },
};
