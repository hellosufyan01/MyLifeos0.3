import { Platform } from 'react-native';
import { changes, clearServerData, setting, syncFinished } from './offline';

export const defaultServer=Platform.OS==='android'?'http://10.0.2.2:5000':'http://localhost:5000';
export async function serverAddress() { return await setting('server') || defaultServer; }
const clean=(server:string)=>server.trim().replace(/\/$/,'');
const DAY=24*60*60*1000;

async function call(server:string,path:string,body:object|undefined,token:string) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),10000);
  try {
    const headers:Record<string,string>={};
    if(body!==undefined) headers['Content-Type']='application/json';
    if(token) headers.Authorization='Bearer '+token;
    const response=await fetch(clean(server)+'/api/v1/'+path,{
      ...(body===undefined?{}:{method:'POST',body:JSON.stringify(body)}),headers,signal:controller.signal
    });
    const result=await response.json();
    if(!response.ok) throw Object.assign(Error(result.error || 'Request failed'),{status:response.status});
    return result;
  } finally {clearTimeout(timer);}
}
let renewing:Promise<void>|undefined;
async function renew(server:string) {
  const renewed=Number(await setting('renewed:'+server)||0);
  const token=await setting('token:'+server);
  if(!token || Date.now()-renewed<DAY) return;
  if(!renewing) renewing=(async()=>{
    try {
      const result=await call(server,'auth/refresh',{},token);
      // Signed out or switched while waiting: leave the stored token alone.
      if(await setting('token:'+server)!==token) return;
      await setting('token:'+server,result.token);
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
  const token=await setting('token:'+key)||'';
  let result;
  try {result=await call(key,path,body,token);}
  catch(error) {
    // Expired or revoked: forget the token so the sign-in form returns. The
    // account name and unsynced changes are kept for signing in again.
    if((error as {status?:number}).status===401 && token && await setting('token:'+key)===token)
      await setting('token:'+key,'');
    throw error;
  }
  // Drop replies that belong to an account that has since signed out.
  if((await setting('session:'+key)||'')!==session) throw Error('The account changed. Refresh to continue.');
  return result;
}
export async function account(server:string) {
  return await setting('token:'+clean(server)) ? await setting('account:'+clean(server))||'' : '';
}
// Unsynced changes and the account they belong to ('' if queued before sign-in existed).
export async function queued(server:string) {
  const key=clean(server);
  return {owner:await setting('account:'+key)||'',count:(await changes(key)).length};
}
export async function signIn(server:string,email:string,password:string,register=false,discard=false) {
  const key=clean(server);
  const result=await call(key,register?'auth/register':'auth/login',{email,password},'');
  await syncFinished(key);
  const previous=await setting('account:'+key);
  await setting('session:'+key,String(Date.now()));
  if(discard || (previous && previous!==result.email)) await clearServerData(key);
  await setting('account:'+key,result.email);
  await setting('token:'+key,result.token);
  await setting('renewed:'+key,String(Date.now()));
}
export async function signOut(server:string) {
  const key=clean(server);
  await syncFinished(key);
  const token=await setting('token:'+key)||'';
  await setting('session:'+key,String(Date.now()));
  await setting('token:'+key,'');
  await setting('account:'+key,'');
  await clearServerData(key);
  // The local data is already gone if the server cannot be reached.
  if(token) await call(key,'auth/logout',{},token).catch(()=>{});
}
