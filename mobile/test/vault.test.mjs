// What is stored on the phone, and what happens to data from earlier versions.
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { test } from 'node:test';
import { opened, preset } from './expo-sqlite.mjs';
import { items } from './expo-secure-store.mjs';

const server = 'http://old';
const old = new DatabaseSync(':memory:');
old.exec(`CREATE TABLE task_cache (server TEXT PRIMARY KEY, data TEXT NOT NULL);
  CREATE TABLE pending (id INTEGER PRIMARY KEY AUTOINCREMENT, server TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL);
  CREATE TABLE pending_errors (id INTEGER PRIMARY KEY, error TEXT NOT NULL);
  INSERT INTO task_cache VALUES ('http://old','[{"id":1,"title":"Private plan"}]');
  INSERT INTO pending(server,action,payload) VALUES ('http://old','create','{"title":"Private note"}');
  INSERT INTO pending_errors VALUES (1,'Task title is required.');`);
preset(old);
const offline = await import('../lib/offline.ts');
const stored = () => ['task_cache', 'record_cache', 'pending', 'pending_errors']
  .flatMap(table => opened().prepare('SELECT * FROM ' + table).all()).map(row => JSON.stringify(row)).join('\n');

test('data from an earlier version is kept and encrypted', async () => {
  assert.equal((await offline.cached(server))[0].title, 'Private plan');
  const [change] = await offline.changes(server);
  assert.deepEqual([JSON.parse(change.payload).title, change.error], ['Private note', 'Task title is required.']);
  assert.doesNotMatch(stored(), /Private|required/);
});

test('new data is encrypted, and each copy looks different', async () => {
  await offline.recordCache(server, 'journal', [{ id: 1, title: 'Dear diary' }]);
  const first = stored();
  await offline.recordCache(server, 'journal', [{ id: 1, title: 'Dear diary' }]);
  assert.doesNotMatch(first, /diary/);
  assert.notEqual(stored(), first);
  assert.equal((await offline.recordCache(server, 'journal'))[0].title, 'Dear diary');
});

test('data that cannot be decrypted is reported, not mistaken for a change', async () => {
  opened().exec("UPDATE pending SET payload='v1:' || substr(payload,4,60) || '00' || substr(payload,66)");
  opened().exec("UPDATE record_cache SET data='v1:00'");
  const [change] = await offline.changes(server);
  assert.match(change.error, /no longer be read/);
  assert.equal(offline.choice(change), '');
  assert.deepEqual(await offline.recordCache(server, 'journal'), []);
  await assert.rejects(offline.sync(server, () => assert.fail('sent')), /need review/);
  await offline.discard(change.id);
  assert.equal(items.size, 1);
});
