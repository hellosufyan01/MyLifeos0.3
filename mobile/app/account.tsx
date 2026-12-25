import { useCallback, useEffect, useState } from 'react';
import { Alert, Button, ScrollView, Text, TextInput } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { account, changePassword, deleteAccount, queued, serverAddress, signIn, signOut } from '../lib/api';

const ink={color:'#fff',marginVertical:6};
const input={color:'#fff',borderWidth:1,borderColor:'#555878',padding:10,borderRadius:8};
export default function AccountScreen() {
  const [server,setServer]=useState('');
  const [current,setCurrent]=useState('');
  const [email,setEmail]=useState('');
  const [password,setPassword]=useState('');
  const [next,setNext]=useState('');
  const [message,setMessage]=useState('');
  const [busy,setBusy]=useState(false);
  useEffect(()=>{void serverAddress().then(setServer);},[]);
  const load=useCallback(async()=>{if(server) setCurrent(await account(server));},[server]);
  useFocusEffect(useCallback(()=>{void load();},[load]));
  async function run(action:()=>Promise<void>,done:string) {
    setBusy(true);
    try {await action();setPassword('');setNext('');setMessage(done);}
    catch(e){setMessage(e instanceof Error?e.message:'Request failed');}
    finally {setBusy(false);await load();}
  }
  // Never send or discard unsynced changes without asking.
  async function submit(register:boolean) {
    const {owner,count}=await queued(server);
    const go=(discard:boolean)=>void run(()=>signIn(server,email,password,register,discard),
      register?'Account created.':'Signed in.');
    if(!count || owner===email.trim().toLowerCase()) return go(false);
    Alert.alert(count+' unsynced changes',
      owner?'They belong to '+owner+'. Signing in as someone else removes them from this device.'
        :'They were saved before sign-in existed. Send them to this account only if they are yours.',[
      {text:'Cancel',style:'cancel'},
      ...(owner?[]:[{text:'Send to this account',onPress:()=>go(false)}]),
      {text:'Discard and sign in',style:'destructive' as const,onPress:()=>go(true)}
    ]);
  }
  return <ScrollView contentContainerStyle={{padding:20,gap:8}}>
    <Text style={{...ink,fontSize:26}}>Account</Text>
    <Text style={ink}>Server · {server}</Text>
    {server.startsWith('http://')&&<Text style={ink}>This connection is not encrypted. Use it only for local development.</Text>}
    <Text style={ink} accessibilityLiveRegion="polite">{message}</Text>
    {current?<>
      <Text style={ink}>Signed in as {current}</Text>
      <Button disabled={busy} title="Sign out" onPress={()=>Alert.alert('Sign out?',
        'Cached records and changes that have not synchronized are removed from this device.',[
        {text:'Cancel',style:'cancel'},
        {text:'Sign out',style:'destructive',onPress:()=>void run(()=>signOut(server),'Signed out.')}
      ])}/>
      <Text style={ink}>To change your password or delete your account, enter your current password first.</Text>
      <TextInput style={input} placeholder="Current password" placeholderTextColor="#aaa" secureTextEntry
        autoCapitalize="none" value={password} onChangeText={setPassword}/>
      <TextInput style={input} placeholder="New password (at least 10 characters)" placeholderTextColor="#aaa"
        secureTextEntry autoCapitalize="none" value={next} onChangeText={setNext}/>
      <Button disabled={busy||!password||next.length<10} title="Change password"
        onPress={()=>void run(()=>changePassword(server,password,next),'Password changed. Other devices were signed out.')}/>
      <Button disabled={busy||!password} color="#c0392b" title="Delete account" onPress={()=>Alert.alert('Delete your account?',
        'This removes '+current+' and all its records from the server and this device. It cannot be undone.',[
        {text:'Cancel',style:'cancel'},
        {text:'Delete account',style:'destructive',onPress:()=>void run(()=>deleteAccount(server,current,password),'Account deleted.')}
      ])}/>
    </>:<>
      <TextInput style={input} placeholder="Email" placeholderTextColor="#aaa" autoCapitalize="none"
        keyboardType="email-address" value={email} onChangeText={setEmail}/>
      <TextInput style={input} placeholder="Password" placeholderTextColor="#aaa" secureTextEntry
        autoCapitalize="none" value={password} onChangeText={setPassword}/>
      <Button disabled={busy||!server} title="Sign in" onPress={()=>void submit(false)}/>
      <Button disabled={busy||!server} title="Create account" onPress={()=>void submit(true)}/>
    </>}
  </ScrollView>;
}
