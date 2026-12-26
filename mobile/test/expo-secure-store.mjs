// In-memory stand-in that enforces the real module's key rule.
export const items = new Map();
export const WHEN_UNLOCKED_THIS_DEVICE_ONLY = 'this-device';
function check(key) {
  if (!/^[A-Za-z0-9._-]+$/.test(key)) throw Error('Invalid key: ' + key);
}
export async function getItemAsync(key) { check(key); return items.get(key) ?? null; }
export async function setItemAsync(key, value) { check(key); items.set(key, value); }
export async function deleteItemAsync(key) { check(key); items.delete(key); }
