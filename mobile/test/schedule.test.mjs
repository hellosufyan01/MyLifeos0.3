// When the phone notifies, and whose reminders it holds.
import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';
import * as api from '../lib/api.ts';
import { today } from '../lib/day.ts';
import * as offline from '../lib/offline.ts';
import { clearReminders, savePreferences, scheduleReminders } from '../lib/notifications.ts';
import { alarms, defaults, DAYS, inQuietHours, LIMIT, validClock } from '../lib/schedule.ts';
import { phone, scheduled } from './expo-notifications.mjs';

const HOUR = 3600e3, DAY = 24 * HOUR;
const now = Date.parse('2030-01-10T06:00:00Z');             // 11:30 in India
const on = { ...defaults, on: true, quiet: false };
const iso = at => new Date(at).toISOString();
const make = values => ({ id: 1, title: 'Medicine', category: 'Medicine', repeat: 'daily', interval: 120, active_start: '09:00',
  active_end: '21:00', water_target: 2000, next_at: '2030-01-10T07:00:00Z', local_when: '2030-01-10T12:30', enabled: true, ...values });
const times = (reminder, prefs = on, water = 0) => alarms([reminder], prefs, now, water, at => new Date(at + 5.5 * HOUR).getUTCHours() * 60 + new Date(at + 5.5 * HOUR).getUTCMinutes()).map(a => iso(a.at));

test('a daily reminder repeats at the same time for a week', () => {
  const found = times(make());
  assert.equal(found.length, DAYS);
  assert.deepEqual(found.slice(0, 2), ['2030-01-10T07:00:00.000Z', '2030-01-11T07:00:00.000Z']);
});

test('a stale daily reminder moves forward and a stale one-time reminder is dropped', () => {
  const old = { next_at: '2029-12-01T07:00:00Z', local_when: '2029-12-01T12:30' };
  assert.equal(times(make(old))[0], '2030-01-10T07:00:00.000Z');
  assert.deepEqual(times(make({ ...old, repeat: 'once' })), []);
  assert.equal(times(make({ repeat: 'once' })).length, 1);
});

test('an interval reminder stays inside its active hours on its own clock', () => {
  const found = times(make({ repeat: 'interval', interval: 240 }));
  // 12:30, 16:30, 20:30, then 09:00 the next day in India.
  assert.deepEqual(found.slice(0, 4), ['2030-01-10T07:00:00.000Z', '2030-01-10T11:00:00.000Z', '2030-01-10T15:00:00.000Z', '2030-01-11T03:30:00.000Z']);
  for (const at of found) {
    const local = new Date(Date.parse(at) + 5.5 * HOUR).toISOString().slice(11, 16);
    assert.ok(local >= '09:00' && local <= '21:00', local);
  }
});

test('quiet hours, muted categories, paused reminders and the switch are respected', () => {
  assert.ok(inQuietHours(23 * 60, defaults) && inQuietHours(6 * 60, defaults) && !inQuietHours(7 * 60, defaults));
  assert.deepEqual(times(make({ next_at: '2030-01-10T17:30:00Z', local_when: '2030-01-10T23:00' }), { ...on, quiet: true }), []);
  assert.deepEqual(times(make(), { ...on, muted: ['Medicine'] }), []);
  assert.deepEqual(times(make({ enabled: false })), []);
  assert.deepEqual(times(make(), { ...on, on: false }), []);
  assert.ok(validClock('07:05') && !validClock('7:05') && !validClock('24:00'));
});

test('a met water target silences only today', () => {
  const water = make({ category: 'Water' });
  assert.equal(times(water, on, 1999)[0], '2030-01-10T07:00:00.000Z');
  assert.equal(times(water, on, 2000)[0], '2030-01-11T07:00:00.000Z');
});

test('finished habits silence only today', () => {
  const habit = make({ category: 'Habit', done_today: true });
  assert.equal(times(habit)[0], '2030-01-11T07:00:00.000Z');
  assert.equal(times({ ...habit, done_today: false })[0], '2030-01-10T07:00:00.000Z');
});

test('the phone limit keeps the earliest reminders', () => {
  const many = alarms([make({ repeat: 'interval', interval: 1 }), make({ id: 2 })], on, now);
  assert.equal(many.length, LIMIT);
  assert.ok(many.some(a => a.key.startsWith('reminder:2:')));
  const start = performance.now();
  alarms(Array.from({ length: 50 }, (_, id) => make({ id, repeat: 'interval', interval: 1, next_at: '2020-01-10T07:00:00Z', local_when: '2020-01-10T12:30' })), { ...on, quiet: true, quietStart: '00:00', quietEnd: '23:59' }, now);
  assert.ok(performance.now() - start < 2000);
});

let server, count = 0;
const save = reminders => offline.recordCache(server, 'planner', [{ id: 1, data: { water_ml: 0, reminders } }]);
beforeEach(async () => {
  server = 'http://phone-' + (++count); scheduled.clear(); phone.granted = true;
  globalThis.fetch = async (url, options) => ({ ok: true, status: 200, json: async () => ({ token: 't', email: JSON.parse(options.body || '{}').email }) });
  await savePreferences(on);
});

test('yesterday\'s finished habits do not silence today', async () => {
  const save = day => offline.recordCache(server, 'planner', [{ id: 1, data: { day, water_ml: 0, reminders: [make({ category: 'Habit', done_today: true })] } }]);
  await save(today(now));
  assert.equal(await scheduleReminders(server, now), DAYS - 1);
  await save('2030-01-01');
  assert.equal(await scheduleReminders(server, now), DAYS);
});

test('the phone follows edits without duplicates', async () => {
  await save([make()]);
  assert.equal(await scheduleReminders(server, now), DAYS);
  await Promise.all([scheduleReminders(server, now), scheduleReminders(server, now)]);
  assert.equal(scheduled.size, DAYS);
  await save([make({ title: 'New name' })]);
  await scheduleReminders(server, now);
  assert.deepEqual([...new Set([...scheduled.values()].map(n => n.content.body))], ['New name']);
  await savePreferences({ ...on, hideTitles: true });
  await scheduleReminders(server, now);
  assert.ok([...scheduled.values()].every(n => !n.content.body.includes('New name')));
  await save([]);
  await scheduleReminders(server, now);
  assert.equal(scheduled.size, 0);
});

test('nothing is scheduled without permission, and other notifications are left alone', async () => {
  scheduled.set('own', { identifier: 'own', content: { body: 'x' } });
  await save([make()]);
  phone.granted = false;
  assert.equal(await scheduleReminders(server, now), 0);
  await clearReminders();
  assert.deepEqual([...scheduled.keys()], ['own']);
});

test('signing out or switching account removes reminders from the phone', async () => {
  await api.signIn(server, 'a@x.test', 'pw');
  await save([make()]);
  await scheduleReminders(server, now);
  await api.signIn(server, 'a@x.test', 'pw');
  assert.equal(scheduled.size, DAYS);
  await api.signIn(server, 'b@x.test', 'pw');
  assert.equal(scheduled.size, 0);
  assert.equal(await scheduleReminders(server, now), 0);
  await save([make()]);
  await scheduleReminders(server, now);
  await api.signOut(server);
  assert.equal(scheduled.size, 0);
});
