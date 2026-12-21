import * as SQLite from 'expo-sqlite';

export type Task = {id:number; title:string; completed:boolean; due:string|null};
type Change = {id:number; action:'create'|'complete'; payload:string};
let database:Promise<SQLite.SQLiteDatabase>|undefined;
function db() {
  if(!database) database=(async()=>{
    const connection=await SQLite.openDatabaseAsync('mylife-preview.db');
    await connection.execAsync(`
      CREATE TABLE IF NOT EXISTS task_cache (server TEXT PRIMARY KEY, data TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS pending (id INTEGER PRIMARY KEY AUTOINCREMENT, server TEXT NOT NULL, action TEXT NOT NULL, payload TEXT NOT NULL);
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
  return (await db()).getAllAsync<Change>('SELECT id,action,payload FROM pending WHERE server=? ORDER BY id',server);
}
export async function enqueue(server:string,action:Change['action'],data:object) {
  const operation_id=Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  await (await db()).runAsync('INSERT INTO pending(server,action,payload) VALUES (?,?,?)',
    server,action,JSON.stringify({...data,operation_id}));
}
export async function discard(id:number) {
  await (await db()).runAsync('DELETE FROM pending WHERE id=?',id);
}
export async function sync(server:string, send:(path:string,body:object)=>Promise<unknown>) {
  for(const change of await changes(server)) {
    const payload=JSON.parse(change.payload);
    const path=change.action==='create'?'tasks':'tasks/'+payload.id+'/complete';
    await send(path,payload);
    await discard(change.id);
  }
}
export async function visible(server:string):Promise<Task[]> {
  const tasks=await cached(server);
  for(const change of await changes(server)) {
    const payload=JSON.parse(change.payload);
    if(change.action==='create') tasks.unshift({id:-change.id,title:payload.title,completed:false,due:null});
    else {
      const task=tasks.find(t=>t.id===payload.id);
      if(task) task.completed=true;
    }
  }
  return tasks;
}
