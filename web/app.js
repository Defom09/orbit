const $ = (id) => document.getElementById(id);
let connected = false;
let busy = false;
const labels = { lock: 'Lock computer', reboot: 'Restart computer', poweroff: 'Shut down computer', launch: 'Open app' };
function message(text) { $('message').textContent = text; }
async function api(path, body) {
  const response = await fetch(`/api/${path}`, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(12000),
  });
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 401) showPairing();
    throw new Error(data.error || 'The request failed.');
  }
  return data;
}
function showPairing() {
  connected = false;
  $('pair-panel').hidden = false;
  $('dashboard').hidden = true;
  $('connection').textContent = 'Not paired';
}
function render(status) {
  connected = true;
  $('pair-panel').hidden = true;
  $('dashboard').hidden = false;
  $('connection').textContent = status.demo ? '● Demo connected' : '● Connected';
  $('pc-name').textContent = status.name;
  $('pc-detail').textContent = `${status.platform} · ${status.session} · ${status.devices} paired device${status.devices === 1 ? '' : 's'}`;
  $('reboot').disabled = $('poweroff').disabled = !status.power;
  $('lock').disabled = !status.lock;
  $('power-hint').hidden = status.power;
  $('apps').replaceChildren();
  for (const app of status.apps) {
    const button = document.createElement('button');
    button.className = 'app';
    button.disabled = !app.available;
    const icon = document.createElement('span'); icon.textContent = app.name.slice(0, 1);
    const name = document.createElement('strong'); name.textContent = app.name;
    const state = document.createElement('span'); state.textContent = app.available ? 'Open ↗' : 'Not installed';
    button.append(icon, name, state);
    button.addEventListener('click', () => action('launch', app.id, app.name));
    $('apps').append(button);
  }
  if (!status.apps.length) $('apps').textContent = 'Add your favorite apps in the PC configuration.';
  $('events').replaceChildren();
  for (const event of status.events.slice(0, 5)) {
    const row = document.createElement('li');
    const time = document.createElement('time'); time.textContent = event.time;
    const text = document.createElement('span'); text.textContent = event.message;
    row.append(time, text); $('events').append(row);
  }
  if (status.demo) message('Demo mode — explore the controls. No actions will run on your PC.');
}
async function refresh(silent = false) {
  try { render(await api('status')); }
  catch (error) {
    if (connected) {
      connected = false;
      $('dashboard').hidden = true;
      $('pair-panel').hidden = false;
      $('connection').textContent = 'Connection lost';
    }
    if (!silent) message(error.message);
  }
}
$('pair-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const button = event.submitter; button.disabled = true;
  try { await api('pair', { code: $('code').value.trim() }); $('code').value = ''; message('Your device is paired.'); await refresh(); }
  catch (error) { message(error.message); }
  finally { button.disabled = false; }
});
$('disconnect').addEventListener('click', async () => {
  try { await api('logout', {}); showPairing(); message('This device has been disconnected.'); }
  catch (error) { message(error.message); }
});
async function action(kind, app, name) {
  if (busy) return;
  busy = true;
  try {
    const prepared = await api('prepare', { action: kind, app });
    $('confirm-title').textContent = kind === 'launch' ? `Open ${name}?` : `${labels[kind]}?`;
    $('confirm-detail').textContent = kind === 'poweroff' ? 'Your PC will go offline. Orbit cannot turn it back on. Save any open work first.' : kind === 'reboot' ? 'Your PC will disconnect and restart. Save any open work first.' : 'This action will run on your connected PC. Confirm within 30 seconds.';
    const dialog = $('confirm'); dialog.returnValue = ''; dialog.showModal();
    const confirmed = await new Promise(resolve => dialog.addEventListener('close', () => resolve(dialog.returnValue === 'confirm'), { once: true }));
    if (!confirmed) return;
    const result = await api('execute', { confirmation: prepared.confirmation });
    message(result.demo ? 'Demo action complete — nothing changed on your PC.' : 'Action requested on your PC.');
    await refresh();
  } catch (error) { message(error.message); }
  finally { busy = false; }
}
for (const kind of ['lock', 'reboot', 'poweroff']) $(kind).addEventListener('click', () => action(kind));
$('transport').textContent = location.protocol === 'https:' ? 'HTTPS connection' : 'Local preview · use private HTTPS remotely';
refresh(true);
setInterval(() => { if (connected && !busy && !document.hidden) refresh(); }, 15000);
