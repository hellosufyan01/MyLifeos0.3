import { useCallback, useState } from 'react';
import { Alert, Button, ScrollView, Text, TextInput } from 'react-native';
import { useFocusEffect } from 'expo-router';
import { clearReminders } from '../lib/notifications';
import { setting } from '../lib/offline';
import { account, awaitingEmail, changePassword, deleteAccount, queued, resendConfirmation, serverAddress, signIn, signOut } from '../lib/api';

const ink={color:'#fff',marginVertical:6};
const input={color:'#fff',borderWidth:1,borderColor:'#555878',padding:10,borderRadius:8};
export default function AccountScreen() {
  const [server,setServer]=useState('');
  const [address,setAddress]=useState('');
  const [current,setCurrent]=useState('');
  const [email,setEmail]=useState('');
  const [password,setPassword]=useState('');
  const [next,setNext]=useState('');
  const [message,setMessage]=useState('');
  const [waiting,setWaiting]=useState(false);
  const [busy,setBusy]=useState(false);
  useFocusEffect(useCallback(()=>{void serverAddress().then(value=>{setServer(value);setAddress(value);});},[]));
  const load=useCallback(async()=>{
    if(!server) return;
    const signedIn=await account(server);
    setCurrent(signedIn);
    // Offline: leave the reminder out rather than guess.
    setWaiting(!!signedIn && await awaitingEmail(server).catch(()=>false));
  },[server]);
  useFocusEffect(useCallback(()=>{void load();},[load]));
  async function run(action:()=>Promise<void>,done:string) {
    setBusy(true);
    try {await action();setPassword('');setNext('');setMessage(done);}
    catch(e){setMessage(e instanceof Error?e.message:'Request failed');}
    finally {setBusy(false);await load();}
  }
  async function connect() {
    const value=address.trim().replace(/\/$/,'');
    if(!/^https?:\/\/[^/]+/.test(value)) throw Error('Enter an HTTP or HTTPS server address.');
    // Reminders set from the old server's account must not stay behind.
    await clearReminders();
    await setting('server',value);setServer(value);setAddress(value);
  }
  // Never send or discard unsynced changes without asking.
  async function submit(register:boolean) {
    const {owner,count}=await queued(server);
    const go=(discard:boolean)=>{
      setMessage('Connecting. A server that was asleep can take a minute.');
      void run(()=>signIn(server,email,password,register,discard),register?'Account created.':'Signed in.');
    };
    if(!count || owner===email.trim().toLowerCase()) return go(false);
    Alert.alert(count+' unsynced changes',
      owner?'They belong to '+owner+'. Signing in as someone else removes them from this device.'
        :'They were saved before sign-in existed. Send them to this account only if they are yours.',[
      {text:'Cancel',style:'cancel'},
      ...(owner?[]:[{text:'Send to this account',onPress:()=>go(false)}]),
      {text:'Discard and sign in',style:'destructive' as const,onPress:()=>go(true)}
    ]);
  }
  return <ScrollView keyboardShouldPersistTaps="handled" contentContainerStyle={{padding:20,gap:8}}>
    <Text style={{...ink,fontSize:26}}>Account</Text>
    <Text style={ink}>Server address</Text>
    <TextInput style={input} accessibilityLabel="Server address" value={address} onChangeText={setAddress} autoCapitalize="none" autoCorrect={false}/>
    <Button disabled={busy||address===server} title="Use this server" onPress={()=>void run(connect,'Server saved.')}/>
    {server.startsWith('http://')&&<Text style={ink}>This connection is not encrypted. Use it only for local development.</Text>}
    <Text style={ink} accessibilityLiveRegion="polite">{message}</Text>
    {current?<>
      <Text style={ink}>Signed in as {current}</Text>
      {waiting&&<>
        <Text style={ink}>Confirm your email to start using the app. Open the link we sent to {current}, then come back here. If you cannot find it, look in your spam folder.</Text>
        <Button disabled={busy} title="I have confirmed" onPress={()=>void run(async()=>{
          if(await awaitingEmail(server)) throw Error('Your email is not confirmed yet.');
        },'Your email is confirmed.')}/>
        <Button disabled={busy} title="Send the link again" onPress={()=>void run(()=>resendConfirmation(server),'A new link is on its way.')}/>
      </>}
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
