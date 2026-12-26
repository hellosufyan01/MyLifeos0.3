import { Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import { clearReminders } from './notifications';
import { changes, clearServerData, setting, syncFinished } from './offline';

export const defaultServer=Platform.OS==='android'?'http://10.0.2.2:5052':'http://localhost:5052';
export async function serverAddress() { return await setting('server') || defaultServer; }
const clean=(server:string)=>server.trim().replace(/\/$/,'');
const DAY=24*60*60*1000;

// Tokens live in the platform secure store (Android Keystore, iOS Keychain),
// one per server address. Its keys allow only letters, digits, '.', '-' and '_'.
const tokenKey=(server:string)=>'token_'+Array.from(server,c=>c.charCodeAt(0).toString(16).padStart(4,'0')).join('');
async function readToken(server:string) {
  // An iOS Keychain entry can outlive an uninstall. Without the matching
  // local account it is ignored.
  if(!await setting('account:'+server)) return '';
  // A value that cannot be decrypted means signing in again.
  try {return await SecureStore.getItemAsync(tokenKey(server))||'';} catch {return '';}
}
async function writeToken(server:string,token:string) {
  if(token) await SecureStore.setItemAsync(tokenKey(server),token,
    {keychainAccessible:SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY});
  else await SecureStore.deleteItemAsync(tokenKey(server));
}

// A free server can sleep and then needs up to a minute for its first answer.
const WAKE=70000;
async function call(server:string,path:string,body:object|undefined,token:string,wait=10000) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),wait);
  try {
    const headers:Record<string,string>={};
    if(body!==undefined) headers['Content-Type']='application/json';
    if(token) headers.Authorization='Bearer '+token;
    const response=await fetch(clean(server)+'/api/v1/'+path,{
      ...(body===undefined?{}:{method:'POST',body:JSON.stringify(body)}),headers,signal:controller.signal
    });
    const result=await response.json();
    if(!response.ok) throw Object.assign(Error(result.error || 'Request failed'),
      {status:response.status,current:result.current,fields:result.fields,confirmEmail:result.confirm_email===true});
    return result;
  } catch(error) {
    if(controller.signal.aborted) throw Error('The server did not answer in time. Try again in a minute.');
    throw error;
  } finally {clearTimeout(timer);}
}
let renewing:Promise<void>|undefined;
async function renew(server:string) {
  const renewed=Number(await setting('renewed:'+server)||0);
  const token=await readToken(server);
  if(!token || Date.now()-renewed<DAY) return;
  if(!renewing) renewing=(async()=>{
    try {
      const result=await call(server,'auth/refresh',{},token);
      // Signed out or switched while waiting: leave the stored token alone.
      if(await readToken(server)!==token) return;
      await writeToken(server,result.token);
      await setting('renewed:'+server,String(Date.now()));
    } catch {} finally {renewing=undefined;}
  })();
  await renewing;
}
// Tokens are stored per server address, so one is never sent to another server.
export async function request(server:string,path:string,body?:object) {
  const key=clean(server);
  const session=await setting('session:'+key)||'';
  await renew(key);
  const token=await readToken(key);
  let result;
  try {result=await call(key,path,body,token);}
  catch(error) {
    // Expired or revoked: forget the token so the sign-in form returns. The
    // account name and unsynced changes are kept for signing in again.
    if((error as {status?:number}).status===401 && token && await readToken(key)===token)
      await writeToken(key,'');
    throw error;
  }
  // Drop replies that belong to an account that has since signed out.
  if((await setting('session:'+key)||'')!==session) throw Error('The account changed. Refresh to continue.');
  return result;
}
export async function account(server:string) {
  return await readToken(clean(server)) ? await setting('account:'+clean(server))||'' : '';
}
// Unsynced changes and the account they belong to ('' if queued before sign-in existed).
export async function queued(server:string) {
  const key=clean(server);
  return {owner:await setting('account:'+key)||'',count:(await changes(key)).length};
}
export async function signIn(server:string,email:string,password:string,register=false,discard=false) {
  const key=clean(server);
  const result=await call(key,register?'auth/register':'auth/login',{email,password},'',WAKE);
  await syncFinished(key);
  const previous=await setting('account:'+key);
  await setting('session:'+key,String(Date.now()));
  if(discard || (previous && previous!==result.email)) await clearServerData(key);
  if(previous!==result.email) await clearReminders();
  await setting('account:'+key,result.email);
  await writeToken(key,result.token);
  await setting('renewed:'+key,String(Date.now()));
}
// True while the server still waits for this account's email address to be confirmed.
export async function awaitingEmail(server:string):Promise<boolean> {
  return (await request(server,'auth/me')).confirm_email===true;
}
export async function resendConfirmation(server:string) {
  await request(server,'auth/resend-confirmation',{});
}
export async function changePassword(server:string,current:string,password:string) {
  const key=clean(server);
  const result=await request(server,'auth/password',{current,password});
  // The server replaces this phone's token as well.
  if(!result.token) return;
  await writeToken(key,result.token);
  await setting('renewed:'+key,String(Date.now()));
}
export async function deleteAccount(server:string,email:string,current:string) {
  await request(server,'auth/delete-account',{email,current});
  // The server has already removed the session, so only local data is left.
  await writeToken(clean(server),'');
  await signOut(server);
}
export async function signOut(server:string) {
  const key=clean(server);
  await syncFinished(key);
  const token=await readToken(key);
  await setting('session:'+key,String(Date.now()));
  await writeToken(key,'');
  await setting('account:'+key,'');
  await clearServerData(key);
  await clearReminders();
  // The local data is already gone if the server cannot be reached.
  if(token) await call(key,'auth/logout',{},token).catch(()=>{});
}
