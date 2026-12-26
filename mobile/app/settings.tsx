import { useCallback, useRef, useState } from 'react';
import { AppState, Button, ScrollView, Text, TextInput } from 'react-native';
import { Link, useFocusEffect } from 'expo-router';
import { request, serverAddress } from '../lib/api';
import { changes, queueAction, recordCache, sync } from '../lib/offline';
import { PendingChanges } from '../components/PendingChanges';

type Snapshot={id:number;name:string;widgets:string[]};
type Settings=Snapshot & {widget_options:Record<string,string>};
const ink={color:'#fff',marginVertical:6};
export default function SettingsScreen() {
  const [server,setServer]=useState('');
  const [snapshot,setSnapshot]=useState<Snapshot|null>(null);
  const [options,setOptions]=useState<Record<string,string>>({});
  const [name,setName]=useState('');
  const [widgets,setWidgets]=useState<string[]>([]);
  const [message,setMessage]=useState('');
  const dirty=useRef(false),busy=useRef(false);
  useFocusEffect(useCallback(()=>{void serverAddress().then(setServer);},[]));
  const refresh=useCallback(async()=>{
    if(!server||busy.current) return;
    busy.current=true;
    try {
      try {await sync(server,(path,body)=>request(server,path,body));setMessage('Synchronized.');}
      catch(e){setMessage('Synchronization paused: '+String(e));}
      try {
        const result=await request(server,'settings') as Settings;
        const current={id:result.id,name:result.name,widgets:result.widgets};
        await recordCache(server,'settings',[current]);
        setOptions(result.widget_options);
        await recordCache(server,'widget_options',[{id:1,options:result.widget_options}]);
      } catch {setMessage('Offline. Showing cached settings.');}
      const cached=(await recordCache(server,'settings'))[0] as Snapshot|undefined;
      const savedOptions=(await recordCache(server,'widget_options'))[0];
      if(savedOptions) setOptions(savedOptions.options as Record<string,string>);
      setSnapshot(cached||null);
      if(cached&&!dirty.current){
        const pending=(await changes(server)).find(c=>JSON.parse(c.payload).path==='settings');
        const values=pending?JSON.parse(pending.payload).body.values:cached;
        setName(values.name);setWidgets(values.widgets);
      } else if(!cached) {dirty.current=false;setName('');setWidgets([]);}
    } finally {busy.current=false;}
  },[server]);
  useFocusEffect(useCallback(()=>{
    void refresh();
    const sub=AppState.addEventListener('change',s=>{if(s==='active') void refresh();});
    const timer=setInterval(()=>{if(AppState.currentState==='active') void refresh();},30000);
    return ()=>{sub.remove();clearInterval(timer);};
  },[refresh]));
  async function save() {
    if(!snapshot) {setMessage('Connect once to load settings.');return;}
    try {
      if((await changes(server)).some(c=>JSON.parse(c.payload).path==='settings')) {
        setMessage('A settings change is already pending.');return;
      }
      await queueAction(server,'settings','settings',{expected:snapshot,values:{name,widgets}});
      dirty.current=false;await refresh();
    } catch(e){setMessage(String(e));}
  }
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:20,gap:8}}>
    <Text style={{...ink,fontSize:26}}>Settings</Text><Text style={ink}>{message}</Text>
    <PendingChanges server={server} onChanged={()=>void refresh()}/>
    <Text style={ink}>Display name</Text>
    <TextInput style={{color:'#fff',borderWidth:1,borderColor:'#555878',padding:10}} value={name}
      onChangeText={v=>{dirty.current=true;setName(v);}}/>
    <Text style={ink}>Dashboard widgets</Text>
    {Object.entries(options).map(([key,label])=><Button key={key} title={(widgets.includes(key)?'✓ ':'')+label}
      onPress={()=>{dirty.current=true;setWidgets(w=>w.includes(key)?w.filter(k=>k!==key):[...w,key]);}}/>)}
    <Button title="Save settings" onPress={()=>void save()}/>
    <Button title="Refresh" onPress={()=>{dirty.current=false;void refresh();}}/>
    {([['/account','Account and server'],['/notifications','Notifications'],['/about','About this preview']] as const).map(([href,label])=>
      <Link key={href} href={href} style={{color:'#a9afff',paddingVertical:14,fontSize:16}}>{label}</Link>)}
  </ScrollView>;
}
