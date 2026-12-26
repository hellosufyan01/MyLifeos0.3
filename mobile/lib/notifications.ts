import { Platform } from 'react-native';
import * as Notifications from 'expo-notifications';
import { recordCache, setting } from './offline';
import { alarms, defaults, type Preferences, type Reminder } from './schedule';

const CHANNEL='reminders';
export async function preferences():Promise<Preferences> {
  try {return {...defaults,...JSON.parse(await setting('notifications')||'{}')};} catch {return defaults;}
}
export async function savePreferences(value:Preferences) {
  await setting('notifications',JSON.stringify(value));
}
export async function askPermission() {
  if(Platform.OS==='android')
    await Notifications.setNotificationChannelAsync(CHANNEL,{name:'Reminders',importance:Notifications.AndroidImportance.DEFAULT});
  return (await Notifications.requestPermissionsAsync()).granted;
}
let running:Promise<number>=Promise.resolve(0);
// One at a time, so two screens refreshing together cannot schedule twice.
function inTurn(work:()=>Promise<number>) {
  running=running.catch(()=>0).then(work);
  return running;
}
async function ours() {
  return (await Notifications.getAllScheduledNotificationsAsync()).filter(n=>n.identifier.startsWith('reminder:'));
}
// Makes the phone's schedule match the saved reminders. Returns how many are set.
export function scheduleReminders(server:string,now=Date.now()) {
  return inTurn(async()=>{
    const prefs=await preferences();
    const planner=(await recordCache(server,'planner'))[0]?.data as {water_ml:number;reminders:Reminder[]}|undefined;
    const allowed=prefs.on && (await Notifications.getPermissionsAsync()).granted;
    const wanted=allowed && planner?alarms(planner.reminders,prefs,now,planner.water_ml):[];
    const body=(title:string)=>prefs.hideTitles?'You have a reminder.':title;
    const waiting=new Map((await ours()).map(n=>[n.identifier,n.content.body]));
    for(const alarm of wanted) {
      if(waiting.get(alarm.key)===body(alarm.title)) {waiting.delete(alarm.key);continue;}
      await Notifications.scheduleNotificationAsync({identifier:alarm.key,
        content:{title:'MyLife OS',body:body(alarm.title)},
        trigger:{type:Notifications.SchedulableTriggerInputTypes.DATE,date:new Date(alarm.at),
          ...(Platform.OS==='android'?{channelId:CHANNEL}:{})}});
      waiting.delete(alarm.key);
    }
    for(const key of waiting.keys()) await Notifications.cancelScheduledNotificationAsync(key);
    return wanted.length;
  });
}
// Used when the account changes: titles must not appear for someone else.
export function clearReminders() {
  return inTurn(async()=>{
    for(const item of await ours()) await Notifications.cancelScheduledNotificationAsync(item.identifier);
    await Notifications.dismissAllNotificationsAsync();
    return 0;
  });
}
export async function sendTest() {
  await Notifications.scheduleNotificationAsync({content:{title:'MyLife OS',body:'Notifications are working.'},
    trigger:{type:Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,seconds:5,
      ...(Platform.OS==='android'?{channelId:CHANNEL}:{})}});
}
