// Keeps changes made without a connection on this device and sends them later.
// Each change has its own key, so two open tabs never overwrite each other's.
const CHANGE = 'mylife-change-';
const account = document.querySelector('meta[name=mylife-account]')?.content || localStorage.getItem('mylife-account') || '';
const recordTypes = () => JSON.parse(localStorage.getItem('mylife-types') || '{}');
const typeName = kind => recordTypes()[kind]?.label || kind;
const signedIn = Boolean(document.querySelector('meta[name=mylife-account]')?.content);
const newId = () => Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);

function pendingChanges() {
  const found = [];
  for (let i = 0; i < localStorage.length; i++) {
    const key = localStorage.key(i);
    if (!key.startsWith(CHANGE)) continue;
    const change = JSON.parse(localStorage.getItem(key));
    // Another person's changes stay hidden until they sign in here again.
    if (change.account === account) found.push({...change, key});
  }
  return found.sort((a, b) => a.made - b.made || a.key.localeCompare(b.key));
}
function keepChange({key, ...change}) {
  localStorage.setItem(key || CHANGE + newId(), JSON.stringify(change));
}
function dropChange(change) { localStorage.removeItem(change.key); }
const isEdit = change => /^records\/\w+\/\d+$/.test(change.path) && !change.body.delete;

// Adds a change, or folds it into one already waiting for the same record.
function queueChange(change) {
  if (!account) throw Error('Sign in once while connected, then you can add records offline.');
  const same = /\d$/.test(change.path) && pendingChanges().find(old => old.path === change.path);
  if (same && isEdit(change) && isEdit(same)) {
    const edited = Object.entries(change.body.values).filter(([name, value]) =>
      String(value ?? '') !== String(change.body.expected?.[name] ?? ''));
    change.body = {...same.body, values: {...same.body.values, ...Object.fromEntries(edited)}, operation_id: newId()};
    delete change.body.reviewed;
  }
  keepChange({...change, account, made: same ? same.made : Date.now()});
  if (same) dropChange(same);
  drawPending();
}

// Turns a page form into a request that is safe to send twice, or nothing if
// the form only works while connected.
function formChange(form, body) {
  const [, area, kind, id] = form.getAttribute('action').split('/');
  const values = Object.fromEntries(body);
  const operation_id = newId(), day = document.body.dataset.day;
  const snapshot = (() => { try { return JSON.parse(values._expected); } catch { return null; } })();
  delete values._expected;
  if (area === 'record') {
    const name = values.title || values.name || '';
    if (!id) return {path: 'records/' + kind, label: 'New · ' + typeName(kind) + ' · ' + name, body: {values, operation_id}};
    return snapshot && {path: `records/${kind}/${id}`, label: 'Edit · ' + typeName(kind) + ' · ' + name,
      body: {values, expected: snapshot, merge: true, operation_id}};
  }
  const title = snapshot?.title || snapshot?.name || '';
  if (area === 'complete' && snapshot) return {path: `records/${kind}/${id}`, label: 'Mark · ' + typeName(kind) + ' · ' + title,
    body: {values: {...snapshot, completed: !snapshot.completed}, expected: snapshot, merge: true, operation_id}};
  if (area === 'delete' && snapshot) return {path: `records/${kind}/${id}`, label: 'Delete · ' + typeName(kind) + ' · ' + title,
    body: {expected: snapshot, delete: true, operation_id}};
  if (area === 'check') return {path: 'checkins', label: 'Habit check-in · ' + form.dataset.name,
    body: {habit_id: Number(kind), day, completed: !form.dataset.checked, operation_id}};
  if (area === 'quick' && kind === 'water') return {path: 'planner/water', label: `Water · ${values.ml} ml`,
    done: `Added ${values.ml} ml of water.`, body: {ml: values.ml, day, operation_id}};
  if (area === 'bulk' && form.dataset.single) return {path: `tasks/${values.ids}/complete`,
    label: 'Complete task · ' + form.dataset.single, body: {operation_id}};
  return null;
}

// 'sent', 'refused' (needs the person), 'signin' or 'offline'. Other failures throw.
async function sendChange(change) {
  let response, result;
  try {
    response = await fetch('/api/v1/' + change.path,
      {method: 'POST', headers: csrfHeaders({'Content-Type': 'application/json'}), body: JSON.stringify(change.body)});
    result = await response.json();
  } catch { return 'offline'; }  // Includes a reply that was cut off. The server ignores repeats.
  if (response.ok) return 'sent';
  if (response.status === 401) return 'signin';
  if (response.status === 404 && change.body.delete) return 'sent';  // Already deleted.
  if (![400, 404, 409].includes(response.status)) throw Error(result.error || 'Could not save.');
  Object.assign(change, {error: result.error, status: response.status, current: result.current, fields: result.fields});
  return 'refused';
}

// Used by the page's own forms. Returns true when the page should reload.
async function submitChange(change) {
  const outcome = await sendChange(change);
  if (outcome === 'sent') return true;
  if (change.status === 400) throw Error(change.error);  // The form stays open to be corrected.
  queueChange(change);
  if (outcome === 'signin') { location.href = '/login'; return false; }
  message(outcome === 'offline' ? 'No connection. Saved on this device and sent when you reconnect.'
    : 'This record changed elsewhere. Choose which version to keep.');
  return false;
}

let sending = false;
async function sendPending() {
  if (!signedIn || sending) return;
  sending = true;
  let sent = 0;
  try {
    for (const change of pendingChanges()) {
      if (change.error) continue;
      const outcome = await sendChange(change);
      if (outcome === 'offline' || outcome === 'signin') break;
      // Discarded or replaced in the meantime, possibly in another tab.
      if (localStorage.getItem(change.key) === null) continue;
      if (outcome === 'sent') { dropChange(change); sent++; } else keepChange(change);
    }
  } catch (error) { message(error.message); }
  finally { sending = false; }
  drawPending();
  if (sent) {
    message(sent === 1 ? '1 change was sent.' : sent + ' changes were sent.');
    checkForUpdates();
  }
}

function resolveMine(change) {
  const {path, body, current} = change;
  if (current && isEdit(change)) body.reviewed = current;
  else if (current) body.expected = path === 'checkins' ? current.completed : current;
  else { change.path = path.split('/').slice(0, 2).join('/'); delete body.expected; }  // Deleted elsewhere.
  body.operation_id = newId();
  for (const name of ['error', 'status', 'current', 'fields']) delete change[name];
  keepChange(change);
}
function drawPending() {
  const box = document.querySelector('#pending');
  if (!box) return;
  const changes = pendingChanges();
  box.hidden = !changes.length;
  box.replaceChildren();
  const add = (parent, tag, text) => { const node = document.createElement(tag); node.textContent = text; parent.append(node); return node; };
  const shown = value => value === null || value === undefined || value === '' ? 'empty' : value === true ? 'Yes' : value === false ? 'No' : value;
  add(box, 'h2', changes.length === 1 ? '1 change is waiting on this device' : changes.length + ' changes are waiting on this device');
  for (const change of changes) {
    const row = add(box, 'div', ''); row.className = 'pending';
    add(row, 'b', change.label);
    add(row, 'p', change.error || 'Will be sent when you reconnect.');
    const labels = recordTypes()[change.path.split('/')[1]]?.fields || {};
    for (const name of change.fields || [])
      add(row, 'p', `${labels[name]?.label || name}: yours is ${shown(change.body.values[name])}, the server has ${shown(change.current[name])}`);
    const actions = add(row, 'div', ''); actions.className = 'actions';
    const button = (text, run) => { const b = add(actions, 'button', text); b.type = 'button'; b.className = 'chip';
      b.onclick = () => { run(); drawPending(); sendPending(); }; };
    if (change.current) button('Keep mine', () => resolveMine(change));
    else if (change.status === 404 && isEdit(change)) button('Save as a new record', () => resolveMine(change));
    if (change.current) button('Keep the server version', () => dropChange(change));
    else button('Discard', () => { if (confirm('Discard this change?')) dropChange(change); });
  }
}
function forgetChanges() {
  pendingChanges().forEach(dropChange);
  localStorage.removeItem('mylife-account');
}

if (signedIn) {
  localStorage.setItem('mylife-account', account);
  // The offline page builds its forms from these field names. They hold no records.
  fetch('/api/v1/record-types', {headers: {'X-Background': '1'}}).then(r => r.ok ? r.text() : '')
    .then(text => { if (text) localStorage.setItem('mylife-types', text); }).catch(() => {});
  document.addEventListener('submit', event => {
    if (event.target.getAttribute('action') !== '/logout') return;
    const count = pendingChanges().length;
    if (count && !confirm(`${count} unsent ${count === 1 ? 'change' : 'changes'} on this device will be lost. Sign out anyway?`)) {
      event.preventDefault(); return;
    }
    forgetChanges();
  });
  window.addEventListener('online', sendPending);
  setInterval(() => { if (!document.hidden && pendingChanges().some(c => !c.error)) sendPending(); }, 15000);
  document.addEventListener('DOMContentLoaded', sendPending);
}
window.addEventListener('storage', drawPending);
document.addEventListener('DOMContentLoaded', drawPending);
