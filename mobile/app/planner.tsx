import { useCallback, useRef, useState } from 'react';
import { AppState, Button, ScrollView, Text, TextInput, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { request, serverAddress } from '../lib/api';
import { changes, queueAction, recordCache, sync } from '../lib/offline';
import { scheduleReminders } from '../lib/notifications';
import { today } from '../lib/day';
import { PendingChanges } from '../components/PendingChanges';

type Planner = {water_ml:number; reminders:{id:number;title:string;local_when:string;zone:string;enabled:boolean}[];
  notices:{id:number;title:string;read:boolean}[]; series:{id:number;title:string;frequency:string;next_day:string;enabled:boolean}[]};
const ink={color:'#fff',marginVertical:6};
const input={color:'#fff',borderColor:'#555878',borderWidth:1,padding:10,borderRadius:8};
export default function PlannerScreen() {
  const [server,setServer]=useState('');
  const [data,setData]=useState<Planner|null>(null);
  const [water,setWater]=useState('250');
  const [title,setTitle]=useState('');
  const [when,setWhen]=useState('');
  const [zone,setZone]=useState(Intl.DateTimeFormat().resolvedOptions().timeZone||'UTC');
  const [seriesTitle,setSeriesTitle]=useState('');
  const [seriesDay,setSeriesDay]=useState(today());
  const [frequency,setFrequency]=useState('daily');
  const [message,setMessage]=useState('');
  const busy=useRef(false);
  useFocusEffect(useCallback(()=>{void serverAddress().then(setServer);},[]));
  const refresh=useCallback(async()=>{
    if(!server||busy.current) return;
    busy.current=true;
    try {
      const initial=await recordCache(server,'planner');
      setData((initial[0]?.data as Planner)||null);
      try {await sync(server,(path,body)=>request(server,path,body));setMessage('Synchronized.');}
      catch(e){setMessage('Synchronization paused: '+String(e));}
      try {
        const fresh=await request(server,'planner?day='+today()) as Planner;
        await recordCache(server,'planner',[{id:1,data:fresh}]);
        await scheduleReminders(server);
      } catch {setMessage('Offline. Showing cached planner.');}
      const cached=await recordCache(server,'planner');
      const view=(cached[0]?.data as Planner)||null;
      if(view) {
        for(const change of await changes(server)) {
          if(change.action!=='record') continue;
          const queued=JSON.parse(change.payload), body=queued.body;
          if(queued.path==='planner/water' && body.day===today()) view.water_ml+=Number(body.ml)||0;
          if(queued.path==='planner/reminders') view.reminders.unshift({id:-change.id,title:body.title,
            local_when:body.when,zone:body.zone,enabled:true});
          if(queued.path==='planner/series') view.series.unshift({id:-change.id,title:body.title,
            frequency:body.frequency,next_day:body.day,enabled:true});
          if(queued.path.startsWith('planner/reminders/')) {
            const item=view.reminders.find(r=>r.id===Number(queued.path.split('/')[2]));
            if(item && typeof body.enabled==='boolean') item.enabled=body.enabled;
          }
          if(queued.path.startsWith('planner/series/')) {
            const item=view.series.find(r=>r.id===Number(queued.path.split('/')[2]));
            if(item && typeof body.enabled==='boolean') item.enabled=body.enabled;
          }
        }
      }
      setData(view);
    } finally {busy.current=false;}
  },[server]);
  useFocusEffect(useCallback(()=>{
    void refresh();
    const sub=AppState.addEventListener('change',s=>{if(s==='active') void refresh();});
    const timer=setInterval(()=>{if(AppState.currentState==='active') void refresh();},30000);
    return ()=>{sub.remove();clearInterval(timer);};
  },[refresh]));
  async function queue(path:string,kind:string,values:object) {
    try {
      if(!server) throw Error('Connect to a server first.');
      await queueAction(server,path,kind,values);await refresh();
      const count=(await changes(server)).length;
      if(count) setMessage(count+' changes pending synchronization.');
    } catch(e){setMessage(String(e));}
  }
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:20,gap:8}}>
    <Text style={{...ink,fontSize:26}}>Planner</Text><Text style={ink}>{message}</Text>
    <Button title="Refresh and synchronize" onPress={()=>void refresh()}/>
    <PendingChanges server={server} onChanged={()=>void refresh()}/>
    <Text style={ink}>Water today · {data?.water_ml??'—'} ml</Text>
    <TextInput style={input} keyboardType="number-pad" value={water} onChangeText={setWater}/>
    <Button title="Log water" onPress={()=>void queue('planner/water','water',{ml:water,day:today()})}/>
    <Text style={{...ink,fontSize:20}}>Reminders</Text>
    <TextInput style={input} placeholder="Title" placeholderTextColor="#aaa" value={title} onChangeText={setTitle}/>
    <TextInput style={input} placeholder="YYYY-MM-DDTHH:mm" placeholderTextColor="#aaa" value={when} onChangeText={setWhen}/>
    <TextInput style={input} value={zone} onChangeText={setZone} autoCapitalize="none"/>
    <Button title="Add one-time reminder" onPress={()=>void queue('planner/reminders','reminders',
      {title,when,zone,repeat:'once',category:'Task'})}/>
    {data?.reminders.map(r=><View key={r.id}><Text style={ink}>{r.title} · {r.local_when} {r.zone} {r.enabled?'':'· Paused'}</Text>
      <Button disabled={r.id<0} title={r.enabled?'Pause':'Resume'} onPress={()=>void queue('planner/reminders/'+r.id,'reminders',
        {enabled:!r.enabled,expected_enabled:r.enabled})}/></View>)}
    <Text style={{...ink,fontSize:20}}>Recurring tasks</Text>
    <TextInput style={input} value={seriesTitle} onChangeText={setSeriesTitle} placeholder="Task title" placeholderTextColor="#aaa"/>
    <TextInput style={input} value={seriesDay} onChangeText={setSeriesDay}/>
    <Button title={'Frequency · '+frequency} onPress={()=>setFrequency(f=>f==='daily'?'weekly':'daily')}/>
    <Button title="Add recurring task" onPress={()=>void queue('planner/series','series',
      {title:seriesTitle,day:seriesDay,frequency})}/>
    {data?.series.map(s=><View key={s.id}><Text style={ink}>{s.title} · {s.frequency} · {s.next_day}</Text>
      <Button disabled={s.id<0} title={s.enabled?'Pause':'Resume'} onPress={()=>void queue('planner/series/'+s.id,'series',
        {enabled:!s.enabled,expected_enabled:s.enabled})}/></View>)}
    <Text style={{...ink,fontSize:20}}>Notifications</Text>
    {data?.notices.map(n=><View key={n.id}><Text style={ink}>{n.title} {n.read?'· Read':'· Unread'}</Text>
      {!n.read&&<Button title="Mark read" onPress={()=>void queue('planner/notices/'+n.id,'notices',{})}/>}</View>)}
  </ScrollView>;
}
