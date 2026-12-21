import { useState } from 'react';
import { Alert, Button, Platform, ScrollView, Text, TextInput, View } from 'react-native';
import { Link } from 'expo-router';
import * as Notifications from 'expo-notifications';
import { changes, discard, enqueue, saveCache, sync, visible, type Task } from '../lib/offline';

const textStyle = {color:'#f4f2ff', marginVertical:6};
const inputStyle = {color:'#ffffff', borderColor:'#555878', borderWidth:1, padding:12, borderRadius:10, marginVertical:6};

export default function Home() {
  const [base,setBase] = useState(Platform.OS==='android'?'http://10.0.2.2:5000':'http://localhost:5000');
  const [tasks,setTasks] = useState<Task[]>([]);
  const [title,setTitle] = useState('');
  const [message,setMessage] = useState('Enter the address of your local development server.');
  const [minutes,setMinutes] = useState('15');
  const [pending,setPending] = useState<number[]>([]);
  const server=()=>base.trim().replace(/\/$/,'');
  async function call(path:string, body?:object) {
    const response=await fetch(base.replace(/\/$/,'')+'/api/v1/'+path, body===undefined?{}:{
      method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)
    });
    const result=await response.json();
    if(!response.ok) throw Error(result.error || 'Request failed');
    return result;
  }
  async function run(action:()=>Promise<void>) {
    try {await action();} catch(error) {setMessage(error instanceof Error?error.message:'Request failed');}
  }
  async function refresh() {
    const address=server();
    try {
      await sync(address,call);
      const fresh=await call('tasks') as Task[];
      await saveCache(address,fresh);
      setMessage('Connected and synchronized.');
    } catch(error) {
      setMessage('Offline or synchronization paused: '+(error instanceof Error?error.message:'Request failed'));
    }
    setTasks(await visible(address));
    setPending((await changes(address)).map(c=>c.id));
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
    <Button title="Connect and load tasks" onPress={()=>run(refresh)}/>
    <Text style={textStyle} accessibilityLiveRegion="polite">{message}</Text>
    <Text style={{...textStyle,fontSize:22}}>Tasks</Text>
    <TextInput style={inputStyle} value={title} onChangeText={setTitle} placeholder="New task" placeholderTextColor="#aaa"/>
    <Button title="Add task" onPress={()=>run(addTask)}/>
    {tasks.map(task=><View key={task.id} style={{backgroundColor:'#232641',padding:12,borderRadius:12}}>
      <Text style={textStyle}>{task.completed?'✓ ':''}{task.title} {task.due||''}</Text>
      {!task.completed&&task.id>0&&<Button title="Complete" onPress={()=>run(()=>completeTask(task))}/>}
    </View>)}
    {pending.length>0&&<View>
      <Text style={textStyle}>{pending.length} pending changes</Text>
      <Button title="Retry synchronization" onPress={()=>run(refresh)}/>
      {pending.map(id=><Button key={id} title={'Discard pending change '+id} onPress={()=>Alert.alert('Discard change?','The local change will be removed.',[
        {text:'Keep',style:'cancel'},{text:'Discard',style:'destructive',onPress:()=>run(async()=>{await discard(id);await refresh();})}
      ])}/>)}
    </View>}
    <Text style={{...textStyle,fontSize:22}}>Local reminder</Text>
    <Text style={textStyle}>Minutes from now</Text>
    <TextInput style={inputStyle} value={minutes} onChangeText={setMinutes} keyboardType="number-pad"/>
    <Button title="Schedule notification" onPress={()=>run(remind)}/>
    <Button title="Cancel all local reminders" onPress={()=>Alert.alert('Cancel reminders?','This removes all scheduled local reminders.',[
      {text:'Keep',style:'cancel'},{text:'Cancel reminders',onPress:()=>run(async()=>{await Notifications.cancelAllScheduledNotificationsAsync();setMessage('Local reminders canceled.');})}
    ])}/>
    <Link href="/about" style={{color:'#a9afff',paddingVertical:16}}>About this preview</Link>
  </ScrollView>;
}
