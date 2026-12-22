// Account isolation in the offline cache and queue.
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import * as api from '../lib/api.ts';
import * as offline from '../lib/offline.ts';

let server, count = 0, expired, sent;
globalThis.fetch = async (url, options) => {
  const path = url.split('/api/v1/')[1];
  const body = options.body ? JSON.parse(options.body) : undefined;
  const reply = (status, data) => ({ ok: status < 400, status, json: async () => data });
  if (path === 'auth/login') return reply(200, { token: 'token-' + body.email, email: body.email });
  if (path.startsWith('auth/')) return reply(200, {});
  const token = options.headers.Authorization?.slice(7);
  if (!token || expired) return reply(401, { error: 'Sign in to continue.' });
  if (body) sent.push({ token, title: body.title });
  return reply(200, { id: sent.length });
};
beforeEach(() => { server = 'http://server-' + (++count); expired = false; sent = []; });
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
