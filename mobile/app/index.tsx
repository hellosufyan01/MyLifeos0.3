import { useCallback, useEffect, useRef, useState } from 'react';
import { Alert, AppState, Button, Platform, ScrollView, Text, TextInput, View } from 'react-native';
import { Link, useFocusEffect } from 'expo-router';
import * as Notifications from 'expo-notifications';
import { enqueue, saveCache, setting, sync, visible, type Task } from '../lib/offline';
import { defaultServer, request, serverAddress } from '../lib/api';
import { PendingChanges } from '../components/PendingChanges';

const textStyle = {color:'#f4f2ff', marginVertical:6};
const inputStyle = {color:'#ffffff', borderColor:'#555878', borderWidth:1, padding:12, borderRadius:10, marginVertical:6};

export default function Home() {
  const [base,setBase] = useState(defaultServer);
  const [address,setAddress] = useState(defaultServer);
  const busy=useRef('');
  const [tasks,setTasks] = useState<Task[]>([]);
  const [title,setTitle] = useState('');
  const [message,setMessage] = useState('Enter the address of your local development server.');
  const [minutes,setMinutes] = useState('15');
  const server=()=>address;
  async function run(action:()=>Promise<void>) {
    try {await action();} catch(error) {setMessage(error instanceof Error?error.message:'Request failed');}
  }
  const refresh=useCallback(async()=> {
    if(busy.current===address) return;
    busy.current=address;
    try {setTasks(await visible(address));} catch {}
    try {
      await sync(address,(path,body)=>request(address,path,body));
      setMessage('Synchronized.');
    } catch(error) {
      setMessage('Synchronization paused: '+(error instanceof Error?error.message:'Request failed'));
    }
    try {
      const fresh=await request(address,'tasks') as Task[];
      await saveCache(address,fresh);
    } catch(error) {
      setMessage((error as {status?:number}).status===401?'Sign in on the Account screen to synchronize.':'Offline. Showing cached tasks.');
    }
    try {
      setTasks(await visible(address));
    } finally {if(busy.current===address) busy.current='';}
  },[address]);
  useEffect(()=>{
    serverAddress().then(value=>{setBase(value);setAddress(value);}).catch(()=>{});
  },[]);
  useFocusEffect(useCallback(()=>{
    void refresh();
    const sub=AppState.addEventListener('change',state=>{if(state==='active') void refresh();});
    const timer=setInterval(()=>{if(AppState.currentState==='active') void refresh();},30000);
    return ()=>{sub.remove();clearInterval(timer);};
  },[refresh]));
  async function connect() {
    const value=base.trim().replace(/\/$/,'');
    if(!/^https?:\/\//.test(value)) throw Error('Enter an HTTP or HTTPS server address.');
    await setting('server',value);setAddress(value);
    if(value===address) await refresh();
  }
  async function addTask() {
    if(!title.trim()) throw Error('Enter a task title.');
    await enqueue(server(),'create',{title:title.trim()});
    setTitle('');await refresh();
  }
  async function completeTask(task:Task) {
    await enqueue(server(),'complete',{id:task.id,expected:{title:task.title,due:task.due}});
    await refresh();
  }
  async function remind() {
    const delay=Number(minutes);
    if(!Number.isInteger(delay)||delay<1||delay>1440) throw Error('Enter 1–1440 minutes.');
    if(Platform.OS==='android') await Notifications.setNotificationChannelAsync('reminders',{name:'Reminders',importance:Notifications.AndroidImportance.DEFAULT});
    const permission=await Notifications.requestPermissionsAsync();
    if(!permission.granted) {setMessage('Notification permission was not granted.');return;}
    await Notifications.scheduleNotificationAsync({
      content:{title:'MyLife OS',body:'Time for your personal reminder.'},
      trigger:{type:Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL,seconds:delay*60,
        ...(Platform.OS==='android'?{channelId:'reminders'}:{})}
    });
    setMessage('Local reminder scheduled.');
  }
  return <ScrollView contentContainerStyle={{padding:22,gap:8}}>
    <Text style={{...textStyle,fontSize:30,fontWeight:'700'}}>MyLife OS</Text>
    <Text style={textStyle}>Development server address</Text>
    <TextInput style={inputStyle} value={base} onChangeText={setBase} autoCapitalize="none"/>
    <Button title="Connect and load tasks" onPress={()=>run(connect)}/>
    <Text style={textStyle} accessibilityLiveRegion="polite">{message}</Text>
    <Text style={{...textStyle,fontSize:22}}>Tasks</Text>
    <TextInput style={inputStyle} value={title} onChangeText={setTitle} placeholder="New task" placeholderTextColor="#aaa"/>
    <Button title="Add task" onPress={()=>run(addTask)}/>
    {tasks.map(task=><View key={task.id} style={{backgroundColor:'#232641',padding:12,borderRadius:12}}>
      <Text style={textStyle}>{task.completed?'✓ ':''}{task.title} {task.due||''}</Text>
      {!task.completed&&task.id>0&&<Button title="Complete" onPress={()=>run(()=>completeTask(task))}/>}
    </View>)}
    <PendingChanges server={address} onChanged={()=>void refresh()}/>
    <Text style={{...textStyle,fontSize:22}}>Local reminder</Text>
    <Text style={textStyle}>Minutes from now</Text>
    <TextInput style={inputStyle} value={minutes} onChangeText={setMinutes} keyboardType="number-pad"/>
    <Button title="Schedule notification" onPress={()=>run(remind)}/>
    <Button title="Cancel all local reminders" onPress={()=>Alert.alert('Cancel reminders?','This removes all scheduled local reminders.',[
      {text:'Keep',style:'cancel'},{text:'Cancel reminders',onPress:()=>run(async()=>{await Notifications.cancelAllScheduledNotificationsAsync();setMessage('Local reminders canceled.');})}
    ])}/>
    <Link href="/account" style={{color:'#a9afff',paddingVertical:16}}>Account and sign in</Link>
    <Link href="/about" style={{color:'#a9afff',paddingVertical:16}}>About this preview</Link>
    <Link href="/records" style={{color:'#a9afff',paddingVertical:16}}>Life records</Link>
    <Link href="/planner" style={{color:'#a9afff',paddingVertical:16}}>Planner</Link>
    <Link href="/calendar" style={{color:'#a9afff',paddingVertical:16}}>Task calendar</Link>
    <Link href="/settings" style={{color:'#a9afff',paddingVertical:16}}>Settings</Link>
  </ScrollView>;
}
