const statusLine=document.querySelector('#planner-status');
let editingReminder=null;
function localDay() {
  const d=new Date();
  return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
}
function editReminder(reminder) {
  const form=document.querySelector('#reminders-form');
  editingReminder=reminder.id;
  for(const name of ['title','category','zone','repeat','interval','active_start','active_end','water_target'])
    form.elements[name].value=reminder[name];
  form.elements.when.value=reminder.local_when;
  form.querySelector('button').textContent='Update reminder';
  form.dispatchEvent(new Event('input',{bubbles:true}));
  form.scrollIntoView({behavior:'smooth',block:'center'});
}
async function api(path, data, background) {
  const response=await fetch('/api/v1/'+path, data===undefined ? {headers:background?{'X-Background':'1'}:{}} : {
    method:'POST',headers:csrfHeaders({'Content-Type':'application/json'}),body:JSON.stringify(data)
  });
  if (response.status===401) location.href='/login';
  const result=await response.json();
  if (!response.ok) throw Error(result.error || 'Request failed');
  return result;
}
function element(tag,text) { const node=document.createElement(tag); node.textContent=text; return node; }
function line(parent,label,actions=[]) {
  const row=element('div',''); row.className='line'; row.append(element('span',label));
  for (const [name,fn] of actions) {const b=element('button',name);b.type='button';b.className='chip';b.onclick=async()=>{try{await fn();await refresh();}catch(e){statusLine.textContent=connectionText(e);}};row.append(b);}
  parent.append(row);
}
async function refresh(background){
  const day=localDay();
  const [data,tasks]=await Promise.all([api('planner?day='+day,undefined,background),api('tasks',undefined,background)]);
  document.querySelector('#water-total').textContent=data.water_ml+' ml logged today';
  for(const id of ['water-history','series-list','reminder-list','notice-list','subtask-list','task-select']) document.getElementById(id).replaceChildren();
  const add=(id,label,actions)=>line(document.getElementById(id),label,actions);
  const action=(kind,id,del=false)=>()=>api('planner/'+kind+'/'+id,del?{delete:true}:{});
  data.water_history.forEach(w=>add('water-history',w.day+' · '+w.ml+' ml',[['Delete',action('water',w.id,true)]]));
  data.series.forEach(s=>add('series-list',s.title+' · '+s.frequency+' · '+s.next_day+(s.enabled?'':' · Paused'),[['Toggle',action('series',s.id)]]));
  data.reminders.forEach(r=>add('reminder-list',r.title+' · '+r.local_when+' '+r.zone+(r.enabled?'':' · Paused'),[['Edit',()=>editReminder(r)],['Toggle',action('reminders',r.id)],['Delete',action('reminders',r.id,true)]]));
  data.notices.forEach(n=>add('notice-list',n.title+(n.read?' · Read':' · Unread'),[['Read',action('notices',n.id)],['Delete',action('notices',n.id,true)]]));
  tasks.forEach(t=>{
    const option=element('option',t.title);option.value=t.id;document.querySelector('#task-select').append(option);
    t.subtasks.forEach(s=>add('subtask-list',t.title+' · '+(s.done?'✓ ':'')+s.title,[['Toggle',action('subtasks',s.id)],['Delete',action('subtasks',s.id,true)]]));
  });
}
for(const [id,kind] of [['water-form','water'],['series-form','series'],['reminders-form','reminders'],['subtasks-form','subtasks']]){
  document.getElementById(id).addEventListener('submit',async event=>{
    event.preventDefault();const form=event.target;
    try{
      const values=Object.fromEntries(new FormData(form));
      if(kind==='reminders' && editingReminder!==null){
        await api('planner/reminders/'+editingReminder,{...values,edit:true});
        editingReminder=null;form.querySelector('button').textContent='Save reminder';
      } else await api('planner/'+kind,kind==='water'?{...values,day:localDay()}:values);
      statusLine.textContent='Saved.';await refresh();
    }
    catch(e){statusLine.textContent=connectionText(e);}
  });
}
document.querySelector('#reminders-form [name=zone]').value=Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
refresh().then(()=>{statusLine.textContent='';}).catch(e=>statusLine.textContent=connectionText(e));
setInterval(()=>refresh(true).catch(e=>statusLine.textContent=connectionText(e)),60000);

