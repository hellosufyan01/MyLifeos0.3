import * as SQLite from 'expo-sqlite';

export type Task = {id:number; title:string; completed:boolean; due:string|null};
type Change = {id:number; action:'create'|'complete'|'record'; payload:string; error?:string};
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
    return connection;
  })();
  return database;
}
export async function cached(server:string):Promise<Task[]> {
  const row=await (await db()).getFirstAsync<{data:string}>('SELECT data FROM task_cache WHERE server=?',server);
  return row?JSON.parse(row.data):[];
}
export async function saveCache(server:string,tasks:Task[]) {
  await (await db()).runAsync('INSERT OR REPLACE INTO task_cache(server,data) VALUES (?,?)',server,JSON.stringify(tasks));
}
export async function changes(server:string):Promise<Change[]> {
  return (await db()).getAllAsync<Change>('SELECT p.id,p.action,p.payload,e.error FROM pending p LEFT JOIN pending_errors e ON e.id=p.id WHERE p.server=? ORDER BY p.id',server);
}
export async function enqueue(server:string,action:Change['action'],data:object) {
  // Without an owner, a queued change could be sent as whoever signs in next.
  if(!await setting('account:'+server)) throw Error('Sign in on the Account screen first.');
  const operation_id=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  await (await db()).runAsync('INSERT INTO pending(server,action,payload) VALUES (?,?,?)',
    server,action,JSON.stringify({...data,operation_id}));
}
export async function discard(id:number) {
  const connection=await db();
  await connection.runAsync('DELETE FROM pending_errors WHERE id=?',id);
  await connection.runAsync('DELETE FROM pending WHERE id=?',id);
}
// Removes everything cached or queued for one server. Used when the account
// changes, so one person's data is never shown to or sent as another.
export async function clearServerData(server:string) {
  const connection=await db();
  await connection.runAsync('DELETE FROM pending_errors WHERE id IN (SELECT id FROM pending WHERE server=?)',server);
  for(const table of ['pending','task_cache','record_cache'])
    await connection.runAsync('DELETE FROM '+table+' WHERE server=?',server);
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
      const failure=error as {status?:number;message?:string};
      if(failure.status && [400,404,409].includes(failure.status)) {
        await (await db()).runAsync('INSERT OR REPLACE INTO pending_errors(id,error) VALUES (?,?)',change.id,failure.message||'Review required');
        blocked++;continue;
      }
      throw error;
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
    await connection.runAsync('INSERT OR REPLACE INTO record_cache(server,kind,data) VALUES (?,?,?)',server,kind,JSON.stringify(rows));
    return rows;
  }
  const row=await connection.getFirstAsync<{data:string}>('SELECT data FROM record_cache WHERE server=? AND kind=?',server,kind);
  return row?JSON.parse(row.data):[];
}
export async function queueRecord(server:string,kind:string,values:object,expected?:RecordRow,remove=false) {
  const path='records/'+kind+(expected?'/'+expected.id:'');
  await enqueue(server,'record',{path,body:{values,expected,delete:remove,
    operation_id:Date.now().toString(36)+'-'+Math.random().toString(36).slice(2)}});
}
export async function queueAction(server:string,path:string,cacheKind:string,values:object) {
  const operation_id=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  await enqueue(server,'record',{path,cacheKind,body:{...values,operation_id}});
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
