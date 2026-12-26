// Account isolation in the offline cache and queue.
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import * as api from '../lib/api.ts';
import * as offline from '../lib/offline.ts';
import { items } from './expo-secure-store.mjs';

let server, count = 0, expired, sent, unconfirmed;
globalThis.fetch = async (url, options) => {
  const path = url.split('/api/v1/')[1];
  const body = options.body ? JSON.parse(options.body) : undefined;
  const reply = (status, data) => ({ ok: status < 400, status, json: async () => data });
  if (path === 'auth/login') return reply(200, { token: 'token-' + body.email, email: body.email });
  if (path === 'auth/me') return reply(200, { confirm_email: unconfirmed });
  if (path === 'auth/password') return reply(200, { token: 'renewed-token' });
  if (path.startsWith('auth/')) return reply(200, {});
  const token = options.headers.Authorization?.slice(7);
  if (!token || expired) return reply(401, { error: 'Sign in to continue.' });
  if (unconfirmed) return reply(403, { error: 'Confirm your address first.', confirm_email: true });
  if (body) sent.push({ token, title: body.title });
  return reply(200, { id: sent.length });
};
beforeEach(() => { server = 'http://server-' + (++count); expired = false; unconfirmed = false; sent = []; });
const send = () => offline.sync(server, (path, body) => api.request(server, path, body));
const add = title => offline.enqueue(server, 'create', { title });

test('nothing can be queued while signed out', async () => {
  await assert.rejects(add('nobody'), /Sign in/);
  await api.signIn(server, 'a@x.test', 'pw');
  await api.signOut(server);
  await assert.rejects(add('after sign-out'), /Sign in/);
  assert.equal((await api.queued(server)).count, 0);
});

test('an expired session keeps unsynced changes for the same account', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await add('written offline');
  expired = true;
  await assert.rejects(send(), /Sign in/);
  assert.equal(await api.account(server), '');
  assert.deepEqual(await api.queued(server), { owner: 'a@x.test', count: 1 });
  await add('still offline');
  expired = false;
  await api.signIn(server, 'a@x.test', 'pw');
  await send();
  assert.deepEqual(sent.map(s => s.title), ['written offline', 'still offline']);
});

test('changes wait on the phone until the email address is confirmed', async () => {
  unconfirmed = true;
  await api.signIn(server, 'a@x.test', 'pw');
  assert.equal(await api.awaitingEmail(server), true);
  await add('written before confirming');
  await assert.rejects(send(), error => error.confirmEmail);
  assert.deepEqual(await api.queued(server), { owner: 'a@x.test', count: 1 });
  unconfirmed = false;
  assert.equal(await api.awaitingEmail(server), false);
  await send();
  assert.deepEqual(sent.map(s => s.title), ['written before confirming']);
});

test('changing the password keeps the new token', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await api.changePassword(server, 'pw', 'a longer password');
  await add('after the change');
  await send();
  assert.deepEqual(sent, [{ token: 'renewed-token', title: 'after the change' }]);
});

test('another account never receives them or sees cached records', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await add('private to A');
  await offline.recordCache(server, 'journal', [{ id: 1, title: 'A diary' }]);
  expired = true;
  await assert.rejects(send());
  expired = false;
  await api.signIn(server, 'b@x.test', 'pw');
  await send();
  assert.deepEqual(sent, []);
  assert.deepEqual(await offline.recordCache(server, 'journal'), []);
});

test('signing out clears the cache and the queue', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await add('gone');
  await offline.saveCache(server, [{ id: 1, title: 'A task' }]);
  await api.signOut(server);
  assert.deepEqual(await offline.cached(server), []);
  assert.deepEqual(await api.queued(server), { owner: '', count: 0 });
});

test('changes saved before sign-in existed can be discarded', async () => {
  await offline.setting('account:' + server, 'old');
  await add('pre-upgrade');
  await offline.setting('account:' + server, '');
  await api.signIn(server, 'b@x.test', 'pw', false, true);
  await send();
  assert.deepEqual(sent, []);
});

test('the token is kept in the secure store, never in the database', async () => {
  items.clear();
  await api.signIn(server, 'a@x.test', 'pw');
  assert.deepEqual([...items.values()], ['token-a@x.test']);
  assert.equal(await offline.setting('token:' + server), undefined);
  await api.signOut(server);
  assert.equal(items.size, 0);
});

test('a token left in the keychain without a local account is ignored', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await offline.setting('account:' + server, '');
  assert.equal(await api.account(server), '');
  await assert.rejects(api.request(server, 'tasks'), /Sign in/);
});

test('each server has its own token', async () => {
  items.clear();
  await api.signIn(server, 'a@x.test', 'pw');
  await api.signIn(server + '/other', 'b@x.test', 'pw');
  assert.equal(items.size, 2);
});

test('deleting the account clears this device, and a refusal keeps everything', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await add('unsynced');
  const real = globalThis.fetch;
  globalThis.fetch = async () => ({ ok: false, status: 400, json: async () => ({ error: 'Your current password is incorrect.' }) });
  try { await assert.rejects(api.deleteAccount(server, 'a@x.test', 'bad'), /incorrect/); }
  finally { globalThis.fetch = real; }
  assert.deepEqual(await api.queued(server), { owner: 'a@x.test', count: 1 });
  await api.deleteAccount(server, 'a@x.test', 'pw');
  assert.equal(await api.account(server), '');
  assert.deepEqual(await api.queued(server), { owner: '', count: 0 });
});

test('signing in waits for a sleeping server, other requests do not', async context => {
  const waits = [];
  const real = globalThis.setTimeout;
  context.mock.method(globalThis, 'setTimeout', (work, wait) => { waits.push(wait); return real(() => {}, 0); });
  await api.signIn(server, 'a@x.test', 'pw');
  assert.ok(waits.shift() >= 60000);
  await api.request(server, 'tasks');
  assert.ok(waits.length && waits.every(wait => wait === 10000));
});

test('a server that does not answer is named as the problem', async context => {
  await api.signIn(server, 'a@x.test', 'pw');
  context.mock.method(globalThis, 'setTimeout', work => { work(); return 0; });
  context.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.ok(options.signal.aborted);
    throw Error('Aborted');
  });
  await assert.rejects(api.request(server, 'tasks'), /did not answer in time/);
});
