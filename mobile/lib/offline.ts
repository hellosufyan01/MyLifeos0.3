import * as SQLite from 'expo-sqlite';
import { repairKey, seal, sealed, unseal } from './vault';

export type Task = {id:number; title:string; completed:boolean; due:string|null};
// `current` is the server's version when it refused a change, and `fields` the
// ones that were changed in both places.
type Refusal = {error:string; status?:number; current?:RecordRow; fields?:string[]};
export type Change = {id:number; action:'create'|'complete'|'record'; payload:string} & Partial<Refusal>;
export type RecordRow = {id:number; [key:string]:unknown};
let database:Promise<SQLite.SQLiteDatabase>|undefined;
function db() {
  if(!database) database=(async()=>{
    const connection=await SQLite.openDatabaseAsync('mylife-preview.db');
    await connection.execAsync(`
      CREATE TABLE IF NOT EXISTS task_cache (server TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS pending (id INTEGER PRIMARY KEY AUTOINCREMENT, server TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS record_cache (server TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(server,kind));
      CREATE TABLE IF NOT EXISTS client_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS pending_errors (id INTEGER PRIMARY KEY, error TEXT NOT NULL);
      DELETE FROM client_settings WHERE key LIKE 'token:%';
    `);
    await sealOldRows(connection);
    return connection;
  })().catch(error=>{database=undefined;throw error;});
  return database;
}
// Earlier versions kept these columns as plain text.
async function sealOldRows(connection:SQLite.SQLiteDatabase) {
  let changed=false;
  for(const [table,column] of [['task_cache','data'],['record_cache','data'],['pending','payload'],['pending_errors','error']]) {
    const rows=await connection.getAllAsync<{row:number;text:string}>(`SELECT rowid AS row,${column} AS text FROM ${table}`);
    for(const {row,text} of rows) if(!sealed(text)) {
      const value=table==='pending_errors'?JSON.stringify({error:text}):text;
      await connection.runAsync(`UPDATE ${table} SET ${column}=? WHERE rowid=?`,await seal(value),row);
      changed=true;
    }
  }
  // Rebuilds the file, so the old text does not stay in unused pages.
  if(changed) await connection.execAsync('VACUUM');
}
const operationId=()=>Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
async function read<T>(text:string|undefined,missing:T):Promise<T> {
  const plain=text===undefined?undefined:await unseal(text);
  return plain===undefined?missing:JSON.parse(plain);
}
export async function cached(server:string):Promise<Task[]> {
  const row=await (await db()).getFirstAsync<{data:string}>('SELECT data FROM task_cache WHERE server=?',server);
  return read<Task[]>(row?.data,[]);
}
export async function saveCache(server:string,tasks:Task[]) {
  await (await db()).runAsync('INSERT OR REPLACE INTO task_cache(server,data) VALUES (?,?)',server,await seal(JSON.stringify(tasks)));
}
export async function changes(server:string):Promise<Change[]> {
  const rows=await (await db()).getAllAsync<Change>('SELECT p.id,p.action,p.payload,e.error FROM pending p LEFT JOIN pending_errors e ON e.id=p.id WHERE p.server=? ORDER BY p.id',server);
  return Promise.all(rows.map(async({id,action,payload,error})=>{
    const plain=await unseal(payload);
    if(plain===undefined) return {id,action:'record' as const,payload:'{"path":"","body":{}}',
      error:'This change can no longer be read on this phone.'};
    return {id,action,payload:plain,...(error?await read<Refusal>(error,{error:'Review required'}):{})};
  }));
}
export async function enqueue(server:string,action:Change['action'],data:object) {
  // Without an owner, a queued change could be sent as whoever signs in next.
  if(!await setting('account:'+server)) throw Error('Sign in on the Account screen first.');
  await (await db()).runAsync('INSERT INTO pending(server,action,payload) VALUES (?,?,?)',
    server,action,await seal(JSON.stringify({...data,operation_id:operationId()})));
}
export async function discard(id:number) {
  const connection=await db();
  await connection.runAsync('DELETE FROM pending_errors WHERE id=?',id);
  await connection.runAsync('DELETE FROM pending WHERE id=?',id);
}
const isRecord=(path:unknown)=>typeof path==='string' && path.startsWith('records/');
// What the person can do with a refused change, besides dropping it.
export function choice(change:Change):'mine'|'copy'|'' {
  if(change.current) return 'mine';
  const {path,body}=JSON.parse(change.payload);
  return change.status===404 && isRecord(path) && !body.delete?'copy':'';
}
// Sends this phone's version after the person has seen the server's.
export async function keepMine(change:Change) {
  const payload=JSON.parse(change.payload),current=change.current;
  const {path='',body=payload}=payload;
  if(choice(change)==='copy') {
    payload.path=path.split('/').slice(0,2).join('/');
    delete body.expected;
  } else if(!current) return;
  else if(isRecord(path) && !body.delete) Object.assign(body,{merge:true,reviewed:current});
  else if(path==='checkins') body.expected=current.completed;
  else if(path.startsWith('planner/')) body.expected_enabled=current.enabled;
  else body.expected=current;
  body.operation_id=operationId();
  const connection=await db();
  await connection.runAsync('UPDATE pending SET payload=? WHERE id=?',await seal(JSON.stringify(payload)),change.id);
  await connection.runAsync('DELETE FROM pending_errors WHERE id=?',change.id);
}
// Drops this phone's version and shows the server's, even before reconnecting.
export async function keepServer(server:string,change:Change) {
  const {path}=JSON.parse(change.payload);
  if(isRecord(path) && change.current) {
    const kind=path.split('/')[1];
    await recordCache(server,kind,(await recordCache(server,kind)).map(row=>row.id===change.current!.id?change.current!:row));
  }
  await discard(change.id);
}
// Removes everything cached or queued for one server. Used when the account
// changes, so one person's data is never shown to or sent as another.
export async function clearServerData(server:string) {
  const connection=await db();
  await connection.runAsync('DELETE FROM pending_errors WHERE id IN (SELECT id FROM pending WHERE server=?)',server);
  for(const table of ['pending','task_cache','record_cache'])
    await connection.runAsync('DELETE FROM '+table+' WHERE server=?',server);
  await repairKey();
}
const syncing=new Map<string,Promise<void>>();
export async function syncFinished(server:string) {
  await syncing.get(server)?.catch(()=>{});
}
export function sync(server:string, send:(path:string,body:object)=>Promise<unknown>) {
  const existing=syncing.get(server);
  if(existing) return existing;
  const work=syncChanges(server,send).finally(()=>syncing.delete(server));
  syncing.set(server,work);
  return work;
}
async function syncChanges(server:string, send:(path:string,body:object)=>Promise<unknown>) {
  let blocked=0;
  for(const change of await changes(server)) {
    if(change.error) {blocked++;continue;}
    // Skip changes removed by a sign-out or account switch after the list was read.
    if(!(await changes(server)).some(c=>c.id===change.id)) continue;
    const payload=JSON.parse(change.payload);
    const path=change.action==='create'?'tasks':change.action==='record'?payload.path:'tasks/'+payload.id+'/complete';
    let result:{id?:number;record?:RecordRow|null};
    try {
      result=await send(path,change.action==='record'?payload.body:payload) as typeof result;
    } catch(error) {
      const failure=error as {status?:number;message?:string;current?:RecordRow;fields?:string[]};
      if(failure.status===404 && isRecord(path) && payload.body.delete) result={record:null};  // Already deleted.
      else if(failure.status && [400,404,409].includes(failure.status)) {
        const refusal:Refusal={error:failure.message||'Review required',status:failure.status,
          current:failure.current,fields:failure.fields};
        await (await db()).runAsync('INSERT OR REPLACE INTO pending_errors(id,error) VALUES (?,?)',
          change.id,await seal(JSON.stringify(refusal)));
        blocked++;continue;
      } else throw error;
    }
    if(change.action==='record') {
      const kind=payload.cacheKind || path.split('/')[1], rows=await recordCache(server,kind);
      const id=result.id ?? payload.body.expected?.id;
      const index=rows.findIndex(row=>row.id===id);
      if(index>=0) rows.splice(index,1);
      if(result.record) rows.unshift(result.record);
      await recordCache(server,kind,rows);
    } else {
      const tasks=await cached(server);
      if(change.action==='create' && result.id && !tasks.some(t=>t.id===result.id))
        tasks.unshift({id:result.id,title:payload.title,completed:false,due:payload.due||null});
      if(change.action==='complete') {
        const task=tasks.find(t=>t.id===payload.id);
        if(task) task.completed=true;
      }
      await saveCache(server,tasks);
    }
    await discard(change.id);
  }
  if(blocked) throw Error(blocked+' pending changes need review.');
}
export async function visible(server:string):Promise<Task[]> {
  const tasks=await cached(server);
  for(const change of await changes(server)) {
    const payload=JSON.parse(change.payload);
    if(change.action==='create') tasks.unshift({id:-change.id,title:payload.title,completed:false,due:null});
    else if(change.action==='complete') {
      const task=tasks.find(t=>t.id===payload.id);
      if(task) task.completed=true;
    }
  }
  return tasks;
}
export async function setting(key:string, value?:string) {
  const connection=await db();
  if(value!==undefined) {
    await connection.runAsync('INSERT OR REPLACE INTO client_settings(key,value) VALUES (?,?)',key,value);
    return value;
  }
  return (await connection.getFirstAsync<{value:string}>('SELECT value FROM client_settings WHERE key=?',key))?.value;
}
export async function recordCache(server:string,kind:string,rows?:RecordRow[]):Promise<RecordRow[]> {
  const connection=await db();
  if(rows!==undefined) {
    await connection.runAsync('INSERT OR REPLACE INTO record_cache(server,kind,data) VALUES (?,?,?)',server,kind,await seal(JSON.stringify(rows)));
    return rows;
  }
  const row=await connection.getFirstAsync<{data:string}>('SELECT data FROM record_cache WHERE server=? AND kind=?',server,kind);
  return read<RecordRow[]>(row?.data,[]);
}
export async function queueRecord(server:string,kind:string,values:object,expected?:RecordRow,remove=false) {
  const path='records/'+kind+(expected?'/'+expected.id:'');
  await enqueue(server,'record',{path,body:{values,expected,delete:remove,
    merge:Boolean(expected) && !remove,operation_id:operationId()}});
}
export async function queueAction(server:string,path:string,cacheKind:string,values:object) {
  await enqueue(server,'record',{path,cacheKind,body:{...values,operation_id:operationId()}});
}
export async function visibleRecords(server:string,kind:string):Promise<RecordRow[]> {
  const rows=await recordCache(server,kind);
  for(const change of await changes(server)) {
    if(change.action!=='record') continue;
    const {path,body}=JSON.parse(change.payload);
    const prefix='records/'+kind;
    if(path!==prefix && !path.startsWith(prefix+'/')) continue;
    if(body.delete) {
      const index=rows.findIndex(r=>r.id===body.expected?.id);
      if(index>=0) rows.splice(index,1);
    } else if(body.expected) {
      const index=rows.findIndex(r=>r.id===body.expected.id);
      if(index>=0) rows[index]={...rows[index],...body.values,_pending:true};
    } else rows.unshift({...body.values,id:-change.id,_pending:true});
  }
  return rows;
}
