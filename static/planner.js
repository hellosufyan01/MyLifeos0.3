const statusLine=document.querySelector('#planner-status');
async function api(path, data) {
  const response=await fetch('/api/v1/'+path, data===undefined ? {} : {
    method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
  });
  const result=await response.json();
  if (!response.ok) throw Error(result.error || 'Request failed');
  return result;
}
function element(tag,text) { const node=document.createElement(tag); node.textContent=text; return node; }
function line(parent,label,actions=[]) {
  const row=element('div',''); row.className='line'; row.append(element('span',label));
  for (const [name,fn] of actions) {const b=element('button',name);b.type='button';b.className='chip';b.onclick=async()=>{try{await fn();await refresh();}catch(e){statusLine.textContent=e.message;}};row.append(b);}
  parent.append(row);
}
async function refresh(){
  const [data,tasks]=await Promise.all([api('planner'),api('tasks')]);
  document.querySelector('#water-total').textContent=data.water_ml+' ml logged today';
  for(const id of ['water-history','series-list','reminder-list','notice-list','subtask-list','task-select']) document.getElementById(id).replaceChildren();
  const add=(id,label,actions)=>line(document.getElementById(id),label,actions);
  const action=(kind,id,del=false)=>()=>api('planner/'+kind+'/'+id,del?{delete:true}:{});
  data.water_history.forEach(w=>add('water-history',w.day+' · '+w.ml+' ml',[['Delete',action('water',w.id,true)]]));
  data.series.forEach(s=>add('series-list',s.title+' · '+s.frequency+' · '+s.next_day+(s.enabled?'':' · Paused'),[['Toggle',action('series',s.id)]]));
  data.reminders.forEach(r=>add('reminder-list',r.title+' · '+r.next_at+(r.enabled?'':' · Paused'),[['Toggle',action('reminders',r.id)],['Delete',action('reminders',r.id,true)]]));
  data.notices.forEach(n=>add('notice-list',n.title+(n.read?' · Read':' · Unread'),[['Read',action('notices',n.id)],['Delete',action('notices',n.id,true)]]));
  tasks.forEach(t=>{
    const option=element('option',t.title);option.value=t.id;document.querySelector('#task-select').append(option);
    t.subtasks.forEach(s=>add('subtask-list',t.title+' · '+(s.done?'✓ ':'')+s.title,[['Toggle',action('subtasks',s.id)],['Delete',action('subtasks',s.id,true)]]));
  });
}
for(const [id,kind] of [['water-form','water'],['series-form','series'],['reminders-form','reminders'],['subtasks-form','subtasks']]){
  document.getElementById(id).addEventListener('submit',async event=>{
    event.preventDefault();const form=event.target;
    try{await api('planner/'+kind,Object.fromEntries(new FormData(form)));statusLine.textContent='Saved.';await refresh();}
    catch(e){statusLine.textContent=e.message;}
  });
}
document.querySelector('#reminders-form [name=zone]').value=Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
refresh().catch(e=>statusLine.textContent=e.message);
setInterval(()=>refresh().catch(e=>statusLine.textContent=e.message),60000);

