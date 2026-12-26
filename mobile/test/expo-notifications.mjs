// In-memory stand-in for the phone's notification schedule.
export const scheduled = new Map();
export const phone = { granted: true };
export const AndroidImportance = { DEFAULT: 3 };
export const SchedulableTriggerInputTypes = { DATE: 'date', TIME_INTERVAL: 'timeInterval' };
export const getPermissionsAsync = async () => ({ granted: phone.granted });
export const requestPermissionsAsync = getPermissionsAsync;
export const setNotificationChannelAsync = async () => null;
export const getAllScheduledNotificationsAsync = async () => [...scheduled.values()];
export const cancelScheduledNotificationAsync = async id => { scheduled.delete(id); };
export const dismissAllNotificationsAsync = async () => {};
export async function scheduleNotificationAsync(request) {
  const identifier = request.identifier ?? String(scheduled.size);
  scheduled.set(identifier, { ...request, identifier });
  return identifier;
}
