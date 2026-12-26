import { useCallback, useState } from 'react';
import { Button, ScrollView, Switch, Text, TextInput, View } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { serverAddress } from '../lib/api';
import { askPermission, preferences, savePreferences, scheduleReminders, sendTest } from '../lib/notifications';
import { defaults, validClock, type Preferences } from '../lib/schedule';

const ink={color:'#fff',marginVertical:6};
const input={color:'#fff',borderWidth:1,borderColor:'#555878',padding:10,borderRadius:8};
const CATEGORIES=['Task','Water','Medicine','Workout','Study','Habit','Routine','Sleep','Payment','Event','Goal'];
export default function NotificationScreen() {
  const [prefs,setPrefs]=useState<Preferences>(defaults);
  const [message,setMessage]=useState('');
  useFocusEffect(useCallback(()=>{void preferences().then(setPrefs);},[]));
  async function save(next:Preferences) {
    setPrefs(next);
    if(!validClock(next.quietStart) || !validClock(next.quietEnd)) {setMessage('Enter times as HH:MM, such as 22:00.');return;}
    try {
      if(next.on && !await askPermission()) {
        setMessage('Notifications are blocked. Allow them for MyLife OS in your phone settings.');
        next={...next,on:false};setPrefs(next);
      } else setMessage('');
      await savePreferences(next);
      const count=await scheduleReminders(await serverAddress());
      if(next.on) setMessage(count+' reminders are set for the next 7 days.');
    } catch(e){setMessage(e instanceof Error?e.message:'Could not save.');}
  }
  const row=(label:string,value:boolean,change:(value:boolean)=>void)=>
    <View key={label} style={{flexDirection:'row',justifyContent:'space-between',alignItems:'center'}}>
      <Text style={{...ink,flex:1}}>{label}</Text><Switch accessibilityLabel={label} value={value} onValueChange={change}/></View>;
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:20,gap:8}}>
    <Text style={ink} accessibilityLiveRegion="polite">{message}</Text>
    {row('Notify me about my reminders',prefs.on,on=>void save({...prefs,on}))}
    {row('Hide what the reminder is about',prefs.hideTitles,hideTitles=>void save({...prefs,hideTitles}))}
    {row('Quiet hours',prefs.quiet,quiet=>void save({...prefs,quiet}))}
    {prefs.quiet&&<><Text style={ink}>Quiet from and until. Reminders in this time are skipped.</Text>
      <TextInput style={input} accessibilityLabel="Quiet from" value={prefs.quietStart} onChangeText={quietStart=>setPrefs({...prefs,quietStart})} onEndEditing={()=>void save(prefs)}/>
      <TextInput style={input} accessibilityLabel="Quiet until" value={prefs.quietEnd} onChangeText={quietEnd=>setPrefs({...prefs,quietEnd})} onEndEditing={()=>void save(prefs)}/></>}
    <Text style={{...ink,fontSize:20}}>Categories</Text>
    {CATEGORIES.map(name=>row(name,!prefs.muted.includes(name),on=>void save({...prefs,
      muted:on?prefs.muted.filter(m=>m!==name):[...prefs.muted,name]})))}
    <Button title="Send a test now" disabled={!prefs.on} onPress={()=>void sendTest().then(()=>setMessage('A test will arrive in about 5 seconds.'))}/>
    <Text style={ink}>Reminders come from the Planner. The phone holds up to 60 for the next 7 days, so open the app at least once a week. Your phone may show them a few minutes late to save battery.</Text>
  </ScrollView>;
}
