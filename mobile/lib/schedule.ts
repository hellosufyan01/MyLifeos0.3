// Works out when a phone should notify, from the reminders the server sent.
// Kept free of phone APIs so it can be tested.
export type Reminder = {id:number; title:string; category:string; repeat:string; interval:number; active_start:string;
  active_end:string; water_target:number; next_at:string; local_when:string; enabled:boolean; done_today?:boolean};
export type Preferences = {on:boolean; hideTitles:boolean; quiet:boolean; quietStart:string; quietEnd:string; muted:string[]};
export type Alarm = {key:string; title:string; at:number};
export const defaults:Preferences={on:false,hideTitles:false,quiet:true,quietStart:'22:00',quietEnd:'07:00',muted:[]};
export const DAYS=7;
// iPhones keep at most 64 scheduled notifications for one app.
export const LIMIT=60;
const MINUTE=60_000, DAY=24*60*MINUTE;
export const validClock=(value:string)=>/^([01]\d|2[0-3]):[0-5]\d$/.test(value);
const minutes=(clock:string)=>Number(clock.slice(0,2))*60+Number(clock.slice(3,5));

export function inQuietHours(minute:number,prefs:Preferences) {
  if(!prefs.quiet) return false;
  const start=minutes(prefs.quietStart), end=minutes(prefs.quietEnd);
  return start<=end ? minute>=start && minute<end : minute>=start || minute<end;
}
const phoneMinute=(at:number)=>{const d=new Date(at);return d.getHours()*60+d.getMinutes();};

export function alarms(reminders:Reminder[],prefs:Preferences,now:number,waterToday=0,minuteOfDay=phoneMinute):Alarm[] {
  if(!prefs.on) return [];
  const end=now+DAYS*DAY, found:Alarm[]=[];
  for(const reminder of reminders) {
    if(!reminder.enabled || prefs.muted.includes(reminder.category)) continue;
    let at=Date.parse(reminder.next_at);
    if(Number.isNaN(at)) continue;
    // The server sends the first time in UTC and on the reminder's own clock.
    // The gap between them holds until a clock change, and each sync renews it.
    const gap=Date.parse(reminder.local_when+'Z')-Math.floor(at/MINUTE)*MINUTE;
    const from=minutes(reminder.active_start), until=minutes(reminder.active_end);
    const doneToday=reminder.done_today || reminder.category==='Water' && waterToday>=reminder.water_target;
    const today=Math.floor((now+gap)/DAY);
    // Enough steps for one-minute intervals; the limit below is reached long before.
    for(let count=0,step=0;count<LIMIT && step<DAYS*1440 && at<=end;step++) {
      if(reminder.repeat==='interval') {
        const day=Math.floor((at+gap)/DAY)*DAY, minute=(at+gap-day)/MINUTE;
        if(minute<from) at=day+from*MINUTE-gap;
        else if(minute>until) {at=day+DAY+from*MINUTE-gap;continue;}
      }
      const satisfied=doneToday && Math.floor((at+gap)/DAY)===today;
      if(at>now && !satisfied && !inQuietHours(minuteOfDay(at),prefs)) {
        found.push({key:'reminder:'+reminder.id+':'+at,title:reminder.title,at});
        count++;
      }
      if(reminder.repeat==='once') break;
      const length=reminder.repeat==='daily'?DAY:reminder.interval*MINUTE;
      // Jump over the time the phone was away in one go.
      at+=Math.max(1,Math.floor((now-at)/length))*length;
    }
  }
  return found.sort((a,b)=>a.at-b.at).slice(0,LIMIT);
}
