// Two devices, one account and the real server, with the connection cut on purpose.
// Needs Python with requirements.txt installed; PYTHON names the interpreter.
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { after, before, beforeEach, test } from 'node:test';
import { fileURLToPath } from 'node:url';
import * as api from '../lib/api.ts';
import * as offline from '../lib/offline.ts';

const PORT = 15077, folder = mkdtempSync(join(tmpdir(), 'mylife-'));
// The app keeps separate data per server address, so two names for one server act as two phones.
const phone = `http://127.0.0.1:${PORT}`, tablet = `http://localhost:${PORT}`;
const network = globalThis.fetch;
let link = {}, server, accounts = 0;
globalThis.fetch = async (url, options) => {
  const state = link[new URL(url).origin];
  if (state === 'down') throw TypeError('Network request failed');
  const response = await network(url, options);
  // The server did the work, but its answer never arrived.
  if (state === 'reply lost' && options.method === 'POST') throw TypeError('Network request failed');
  return response;
};
before(async () => {
  const env = { ...process.env, MYLIFE_DATABASE: join(folder, 'test.db'), MYLIFE_PORT: String(PORT) };
  delete env.DATABASE_URL;
  server = spawn(process.env.PYTHON || 'python3', ['app.py'],
    { cwd: fileURLToPath(new URL('../..', import.meta.url)), env, stdio: 'ignore' });
  for (let i = 0; ; i++) {
    try { await network(phone + '/health'); return; }
    catch (error) { if (i > 60) throw error; await new Promise(done => setTimeout(done, 250)); }
  }
});
after(async () => {
  const stopped = new Promise(done => server.once('exit', done));
  server.kill(); await stopped;
  rmSync(folder, { recursive: true, force: true });
});
beforeEach(async () => {
  link = {};
  const email = `sync${++accounts}@example.test`;
  for (const device of [phone, tablet]) await api.signOut(device);
  await api.signIn(phone, email, 'correct horse battery', true);
  await api.signIn(tablet, email, 'correct horse battery');
});
const send = device => offline.sync(device, (path, body) => api.request(device, path, body));
async function pull(device, kind = 'tasks') {
  return offline.recordCache(device, kind, await api.request(device, 'records/' + kind));
}
async function shared(values = { title: 'Essay' }) {
  await offline.queueRecord(phone, 'tasks', values);
  await send(phone);
  await pull(phone);
  return (await pull(tablet))[0];
}
const edit = (device, row, values) => offline.queueRecord(device, 'tasks', { ...row, ...values }, row);

test('work done offline arrives once after reconnecting', async () => {
  link[phone] = 'down';
  await offline.queueRecord(phone, 'tasks', { title: 'Offline one' });
  await offline.queueRecord(phone, 'tasks', { title: 'Offline two' });
  await assert.rejects(send(phone), /Network/);
  assert.equal((await offline.visibleRecords(phone, 'tasks')).length, 2);
  link = {};
  await send(phone);
  assert.deepEqual((await pull(tablet)).map(r => r.title), ['Offline two', 'Offline one']);
  assert.equal((await offline.changes(phone)).length, 0);
});

test('a lost reply does not create a duplicate', async () => {
  link[phone] = 'reply lost';
  await offline.queueRecord(phone, 'expenses', { title: 'Lunch', amount: '120' });
  for (let i = 0; i < 3; i++) await assert.rejects(send(phone), /Network/);
  link = {};
  await send(phone);
  assert.equal((await pull(tablet, 'expenses')).length, 1);
});

test('edits to different fields on both devices are combined', async () => {
  const row = await shared();
  link[phone] = 'down';
  await edit(phone, row, { title: 'Final essay' });
  await edit(tablet, row, { due: '2030-01-02' });
  await send(tablet);
  link = {};
  await send(phone);
  for (const device of [phone, tablet]) {
    const [result] = await pull(device);
    assert.deepEqual([result.title, result.due], ['Final essay', '2030-01-02']);
  }
});

async function conflict() {
  const row = await shared();
  await edit(phone, row, { title: 'Phone' });
  await edit(tablet, row, { title: 'Tablet', due: '2030-01-02' });
  await send(tablet);
  await assert.rejects(send(phone), /need review/);
  const [change] = await offline.changes(phone);
  assert.deepEqual([change.fields, change.current.title, offline.choice(change)], [['title'], 'Tablet', 'mine']);
  assert.equal((await pull(tablet))[0].title, 'Tablet');
  return change;
}
test('keeping my version changes only what I edited', async () => {
  await offline.keepMine(await conflict());
  await send(phone);
  const [row] = await pull(tablet);
  assert.deepEqual([row.title, row.due], ['Phone', '2030-01-02']);
});
test('keeping the server version shows it even while offline', async () => {
  const change = await conflict();
  link[phone] = 'down';
  await offline.keepServer(phone, change);
  assert.equal((await offline.visibleRecords(phone, 'tasks'))[0].title, 'Tablet');
  assert.equal((await offline.changes(phone)).length, 0);
});

test('an edit to a record deleted elsewhere can be saved as a new one', async () => {
  const row = await shared();
  await edit(phone, row, { title: 'Still wanted' });
  await offline.queueRecord(tablet, 'tasks', {}, row, true);
  await send(tablet);
  await assert.rejects(send(phone), /need review/);
  const [change] = await offline.changes(phone);
  assert.equal(offline.choice(change), 'copy');
  await offline.keepMine(change);
  await send(phone);
  assert.deepEqual((await pull(tablet)).map(r => r.title), ['Still wanted']);
});

test('deleting on both devices needs no review, and a newer version is never deleted', async () => {
  let row = await shared();
  for (const device of [phone, tablet]) await offline.queueRecord(device, 'tasks', {}, row, true);
  await send(phone);
  await send(tablet);
  assert.deepEqual(await pull(phone), []);
  row = await shared({ title: 'Second' });
  await offline.queueRecord(phone, 'tasks', {}, row, true);
  await edit(tablet, row, { title: 'Newer' });
  await send(tablet);
  await assert.rejects(send(phone), /need review/);
  assert.equal((await pull(tablet))[0].title, 'Newer');
  await offline.keepMine((await offline.changes(phone))[0]);
  await send(phone);
  assert.deepEqual(await pull(tablet), []);
});

test('check-ins, settings and task completion can all be settled', async () => {
  await offline.queueRecord(phone, 'habits', { name: 'Read' });
  await send(phone);
  const [habit] = await pull(phone, 'habits'), task = await shared();
  const settings = await api.request(phone, 'settings');
  const before = { id: 1, name: settings.name, widgets: settings.widgets };
  for (const device of [tablet, phone]) {
    await offline.queueAction(device, 'checkins', 'checkins', { habit_id: habit.id, day: '2030-01-01', expected: null, completed: device === tablet });
    await offline.queueAction(device, 'settings', 'settings', { expected: before, values: { name: device === tablet ? 'T' : 'P', widgets: [] } });
  }
  await edit(tablet, task, { title: 'Renamed' });
  await offline.enqueue(phone, 'complete', { id: task.id, expected: { title: task.title, due: task.due } });
  await send(tablet);
  await assert.rejects(send(phone), /3 pending/);
  for (const change of await offline.changes(phone)) await offline.keepMine(change);
  await send(phone);
  assert.equal((await api.request(tablet, 'checkins'))[0].completed, false);
  assert.equal((await api.request(tablet, 'settings')).name, 'P');
  assert.deepEqual((await pull(tablet)).map(r => [r.title, r.completed]), [['Renamed', true]]);
});
