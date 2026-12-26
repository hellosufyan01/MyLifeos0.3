import { useCallback, useState } from 'react';
import { AppState, Button, ScrollView, Text, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { request, serverAddress } from '../lib/api';
import { saveCache, sync, visible, type Task } from '../lib/offline';
import { PendingChanges } from '../components/PendingChanges';

function key(d:Date) {
  return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
}
function shift(d:Date,n:number) {const copy=new Date(d);copy.setDate(copy.getDate()+n);return copy;}
export default function CalendarScreen() {
  const [server,setServer]=useState('');
  const [anchor,setAnchor]=useState(new Date());
  const [mode,setMode]=useState<'day'|'week'|'month'>('month');
  const [tasks,setTasks]=useState<Task[]>([]);
  const [message,setMessage]=useState('');
  useFocusEffect(useCallback(()=>{void serverAddress().then(setServer);},[]));
  const refresh=useCallback(async()=>{
    if(!server) return;
    try {
      setTasks(await visible(server));
      try {await sync(server,(path,body)=>request(server,path,body));}
      catch(e){setMessage(String(e));}
      try {await saveCache(server,await request(server,'tasks') as Task[]);}
      catch {setMessage('Offline. Showing cached tasks.');}
      setTasks(await visible(server));
    } catch(e){setMessage(String(e));}
  },[server]);
  useFocusEffect(useCallback(()=>{
    void refresh();
    const sub=AppState.addEventListener('change',s=>{if(s==='active') void refresh();});
    const timer=setInterval(()=>{if(AppState.currentState==='active') void refresh();},30000);
    return ()=>{sub.remove();clearInterval(timer);};
  },[refresh]));
  function move(n:number) {
    if(mode==='month') setAnchor(new Date(anchor.getFullYear(),anchor.getMonth()+n,1));
    else setAnchor(shift(anchor,n*(mode==='week'?7:1)));
  }
  let first=new Date(anchor), count=1;
  if(mode==='month'){first=new Date(anchor.getFullYear(),anchor.getMonth(),1);first=shift(first,-first.getDay());count=42;}
  if(mode==='week'){first=shift(first,-first.getDay());count=7;}
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:20,gap:8}}>
    <Text style={{color:'#fff',fontSize:26}}>Task calendar</Text>
    <Text style={{color:'#ddd'}}>{message}</Text>
    <PendingChanges server={server} onChanged={()=>void refresh()}/>
    <View style={{flexDirection:'row',justifyContent:'space-between'}}>
      {(['day','week','month'] as const).map(m=><Button key={m} title={(mode===m?'✓ ':'')+m} onPress={()=>setMode(m)}/>)}
    </View>
    <View style={{flexDirection:'row',justifyContent:'space-between',alignItems:'center'}}>
      <Button title="Previous" onPress={()=>move(-1)}/>
      <Text style={{color:'#fff'}}>{anchor.toLocaleDateString(undefined,{month:'long',year:'numeric'})}</Text>
      <Button title="Next" onPress={()=>move(1)}/>
    </View>
    {Array.from({length:count},(_,i)=>shift(first,i)).map(day=><View key={key(day)}
      style={{backgroundColor:'#232641',padding:10,borderRadius:8}}>
      <Text style={{color:'#fff',fontWeight:'700'}}>{day.toLocaleDateString(undefined,{weekday:'short',month:'short',day:'numeric'})}</Text>
      {tasks.filter(t=>t.due===key(day)).map(t=><Text key={t.id} style={{color:'#ddd'}}>{t.completed?'✓ ':''}{t.title}</Text>)}
    </View>)}
  </ScrollView>;
}
