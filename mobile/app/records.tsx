import { useCallback, useRef, useState } from 'react';
import { Alert, AppState, Button, ScrollView, Text, TextInput, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { request, serverAddress } from '../lib/api';
import { changes, queueAction, queueRecord, recordCache, setting, sync, visibleRecords, type RecordRow } from '../lib/offline';
import { PendingChanges } from '../components/PendingChanges';

type Field = {label:string; kind:string; choices:string[]|null};
type Types = Record<string,{label:string; fields:Record<string,Field>}>;
const ink={color:'#f4f2ff',marginVertical:5};
const input={color:'#fff',borderColor:'#555878',borderWidth:1,padding:10,borderRadius:8,marginVertical:5};

export default function Records() {
  const [server,setServer]=useState('');
  const [types,setTypes]=useState<Types>({});
  const [kind,setKind]=useState('habits');
  const [rows,setRows]=useState<RecordRow[]>([]);
  const [editing,setEditing]=useState<RecordRow|null>(null);
  const [values,setValues]=useState<Record<string,unknown>>({});
  const [form,setForm]=useState(false);
  const [message,setMessage]=useState('');
  const [checkins,setCheckins]=useState<RecordRow[]>([]);
  const [pendingHabits,setPendingHabits]=useState<number[]>([]);
  const busy=useRef('');
  useFocusEffect(useCallback(()=>{serverAddress().then(setServer).catch(e=>setMessage(String(e)));},[]));
  const refresh=useCallback(async()=>{
    const key=server+'|'+kind;
    if(!server || busy.current===key) return;
    busy.current=key;
    try {
      const saved=await setting('types');
      if(saved) setTypes(JSON.parse(saved));
      setRows(await visibleRecords(server,kind));
      setCheckins(await recordCache(server,'checkins'));
      try {
        await sync(server,(path,body)=>request(server,path,body));
        setMessage('Synchronized.');
      } catch(e) {setMessage('Synchronization paused: '+String(e));}
      try {
        const metadata=await request(server,'record-types') as Types;
        setTypes(metadata);await setting('types',JSON.stringify(metadata));
        const fresh=await request(server,'records/'+kind) as RecordRow[];
        await recordCache(server,kind,fresh);
        if(kind==='habits') await recordCache(server,'checkins',await request(server,'checkins') as RecordRow[]);
      } catch(e) {setMessage('Offline. Showing cached records.');}
      const visible=await visibleRecords(server,kind);
      if(busy.current!==key) return;
      setRows(visible);
      const queued=await changes(server);
      const checkinView=await recordCache(server,'checkins');
      for(const change of queued.filter(c=>c.action==='record')) {
        const payload=JSON.parse(change.payload);
        if(payload.path!=='checkins') continue;
        const body=payload.body, existing=checkinView.find(c=>c.habit_id===body.habit_id&&c.day===body.day);
        if(existing) existing.completed=body.completed;
        else checkinView.push({id:-change.id,habit_id:body.habit_id,day:body.day,completed:body.completed});
      }
      setCheckins(checkinView);
      setPendingHabits(queued.filter(c=>c.action==='record').map(c=>JSON.parse(c.payload))
        .filter(p=>p.path==='checkins').map(p=>p.body.habit_id));
    } catch(e) {setMessage(String(e));}
    finally {if(busy.current===key) busy.current='';}
  },[server,kind]);
  useFocusEffect(useCallback(()=>{
    void refresh();
    const sub=AppState.addEventListener('change',s=>{if(s==='active') void refresh();});
    const timer=setInterval(()=>{if(AppState.currentState==='active') void refresh();},30000);
    return ()=>{sub.remove();clearInterval(timer);};
  },[refresh]));
  function open(row:RecordRow|null) {
    setEditing(row);setValues(row?{...row}:{});setForm(true);
  }
  async function save(remove=false) {
    try {
      if(!server) throw Error('Connect to a server first.');
      await queueRecord(server,kind,values,editing||undefined,remove);
      setForm(false);setEditing(null);await refresh();
    } catch(e) {setMessage(String(e));}
  }
  const now=new Date();
  const today=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
  function checkin(row:RecordRow) {
    const existing=checkins.find(c=>c.habit_id===row.id && c.day===today);
    const expected=existing?Boolean(existing.completed):null;
    void queueAction(server,'checkins','checkins',{habit_id:row.id,day:today,expected,completed:!expected})
      .then(refresh).catch(e=>setMessage(String(e)));
  }
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:20,gap:8}}>
    <Text style={{...ink,fontSize:26,fontWeight:'700'}}>Life records</Text>
    <Text style={ink}>{message}</Text>
    <Button title="Refresh and synchronize" onPress={()=>void refresh()}/>
    <PendingChanges server={server} onChanged={()=>void refresh()}/>
    <Text style={{...ink,fontSize:18}}>Choose a module</Text>
    {Object.entries(types).map(([key,info])=>
      <Button key={key} title={(kind===key?'✓ ':'')+info.label} onPress={()=>{setKind(key);setForm(false);}}/>)}
    {types[kind]&&<>
      <Text style={{...ink,fontSize:22}}>{types[kind].label}</Text>
      <Button title="Add record" onPress={()=>open(null)}/>
      {form&&<View style={{backgroundColor:'#232641',padding:12,borderRadius:10}}>
        {Object.entries(types[kind].fields).map(([name,field])=><View key={name}>
          <Text style={ink}>{field.label}</Text>
          {field.kind==='checkbox'?
            <Button title={values[name]?'Yes':'No'} onPress={()=>setValues(v=>({...v,[name]:!v[name]}))}/>:
            field.choices?
              field.choices.map(choice=><Button key={choice} title={(values[name]===choice?'✓ ':'')+choice}
                onPress={()=>setValues(v=>({...v,[name]:choice}))}/>):
              <TextInput style={input} placeholderTextColor="#aaa"
                placeholder={field.kind==='date'?'YYYY-MM-DD':field.kind==='datetime-local'?'YYYY-MM-DDTHH:mm':''}
                value={String(values[name]??'')} onChangeText={text=>setValues(v=>({...v,[name]:text}))}/>}
        </View>)}
        <Button title="Save" onPress={()=>void save()}/>
        <Button title="Cancel" onPress={()=>setForm(false)}/>
        {editing&&<Button title="Delete" onPress={()=>Alert.alert('Delete record?','This change will synchronize to the server.',[
          {text:'Cancel',style:'cancel'},{text:'Delete',style:'destructive',onPress:()=>void save(true)}
        ])}/>}
      </View>}
      {rows.map(row=><View key={row.id} style={{backgroundColor:'#232641',padding:12,borderRadius:10}}>
        <Text style={ink}>{String(row.title||row.name||types[kind].label)} {row._pending?'· Pending':''}</Text>
        {Object.entries(types[kind].fields).filter(([key])=>key!=='title'&&key!=='name'&&row[key]!=null)
          .map(([key,field])=><Text key={key} style={ink}>{field.label} · {String(row[key])}</Text>)}
        {!row._pending&&<Button title="Edit" onPress={()=>open(row)}/>}
        {kind==='habits' && !row._pending && <Button disabled={pendingHabits.includes(row.id)} title={checkins.some(c=>c.habit_id===row.id&&c.day===today&&c.completed)?'Undo today':'Check in today'}
          onPress={()=>checkin(row)}/>}
      </View>)}
    </>}
  </ScrollView>;
}
