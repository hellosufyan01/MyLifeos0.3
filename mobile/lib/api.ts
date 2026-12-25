import { Platform } from 'react-native';
import { setting } from './offline';

export const defaultServer=Platform.OS==='android'?'http://10.0.2.2:5052':'http://localhost:5052';
export async function serverAddress() { return await setting('server') || defaultServer; }
export async function request(server:string,path:string,body?:object) {
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),10000);
  try {
    const response=await fetch(server.trim().replace(/\/$/,'')+'/api/v1/'+path,{
      ...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),
      signal:controller.signal
    });
    const result=await response.json();
    if(!response.ok) throw Object.assign(Error(result.error || 'Request failed'),{status:response.status});
    return result;
  } finally {clearTimeout(timer);}
}
