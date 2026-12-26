import { useCallback, useRef, useState } from 'react';
import { AppState, Button, ScrollView, Text, TextInput, View } from 'react-native';
import { Link, useFocusEffect } from 'expo-router';
import { enqueue, recordCache, saveCache, sync, visible, type Task } from '../lib/offline';
import { defaultServer, request, serverAddress } from '../lib/api';
import { scheduleReminders } from '../lib/notifications';
import { today } from '../lib/day';
import { PendingChanges } from '../components/PendingChanges';

const textStyle = {color:'#f4f2ff', marginVertical:6};
const inputStyle = {color:'#ffffff', borderColor:'#555878', borderWidth:1, padding:12, borderRadius:10, marginVertical:6};

export default function Home() {
  const [address,setAddress] = useState(defaultServer);
  const busy=useRef('');
  const [tasks,setTasks] = useState<Task[]>([]);
  const [title,setTitle] = useState('');
  const [message,setMessage] = useState('');
  const server=()=>address;
  async function run(action:()=>Promise<void>) {
    try {await action();} catch(error) {setMessage(error instanceof Error?error.message:'Request failed');}
  }
  const refresh=useCallback(async()=> {
    if(busy.current===address) return;
    busy.current=address;
    // A slow answer from the previous server must not replace the current one.
    const current=()=>busy.current===address;
    const say=(text:string)=>{if(current()) setMessage(text);};
    try {setTasks(await visible(address));} catch {}
    try {
      await sync(address,(path,body)=>request(address,path,body));
      say('Synchronized.');
    } catch(error) {
      say('Synchronization paused: '+(error instanceof Error?error.message:'Request failed'));
    }
    try {
      const fresh=await request(address,'tasks') as Task[];
      await saveCache(address,fresh);
      await recordCache(address,'planner',[{id:1,data:await request(address,'planner?day='+today())}]);
      if(current()) await scheduleReminders(address);
    } catch(error) {
      const {status,confirmEmail}=error as {status?:number;confirmEmail?:boolean};
      say(status===401?'Sign in on the Account screen to synchronize.'
        :confirmEmail?'Confirm your email to synchronize. See the Account screen.':'Offline. Showing cached tasks.');
    }
    try {
      const tasks=await visible(address);
      if(current()) setTasks(tasks);
    } finally {if(current()) busy.current='';}
  },[address]);
  useFocusEffect(useCallback(()=>{void serverAddress().then(setAddress);},[]));
  useFocusEffect(useCallback(()=>{
    void refresh();
    const sub=AppState.addEventListener('change',state=>{if(state==='active') void refresh();});
    const timer=setInterval(()=>{if(AppState.currentState==='active') void refresh();},30000);
    return ()=>{sub.remove();clearInterval(timer);};
  },[refresh]));
  async function addTask() {
    if(!title.trim()) throw Error('Enter a task title.');
    await enqueue(server(),'create',{title:title.trim()});
    setTitle('');await refresh();
  }
  async function completeTask(task:Task) {
    await enqueue(server(),'complete',{id:task.id,expected:{title:task.title,due:task.due}});
    await refresh();
  }
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:22,gap:8}}>
    <Text style={{...textStyle,fontSize:30,fontWeight:'700'}}>MyLife OS</Text>
    <Text style={textStyle} accessibilityLiveRegion="polite">{message}</Text>
    <Text style={{...textStyle,fontSize:22}}>Tasks</Text>
    <TextInput style={inputStyle} value={title} onChangeText={setTitle} placeholder="New task" placeholderTextColor="#aaa"/>
    <Button title="Add task" onPress={()=>run(addTask)}/>
    {tasks.map(task=><View key={task.id} style={{backgroundColor:'#232641',padding:12,borderRadius:12}}>
      <Text style={textStyle}>{task.completed?'✓ ':''}{task.title} {task.due||''}</Text>
      {!task.completed&&task.id>0&&<Button title="Complete" onPress={()=>run(()=>completeTask(task))}/>}
    </View>)}
    <PendingChanges server={address} onChanged={()=>void refresh()}/>
    <Link href="/account" style={{color:'#a9afff',paddingVertical:16}}>Account and server</Link>
  </ScrollView>;
}
