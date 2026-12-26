const grid=document.querySelector('#calendar-grid'), board=document.querySelector('#task-board');
const view=document.querySelector('#view'), search=document.querySelector('#search');
const status=document.querySelector('#calendar-status');
let anchor=new Date(), tasks=[];
function dayKey(d){return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');}
function shift(d,n){const result=new Date(d);result.setDate(result.getDate()+n);return result;}
function node(tag,txt){const e=document.createElement(tag);e.textContent=txt;return e;}
function draw(){
  grid.replaceChildren();board.replaceChildren();
  const mode=view.value, filter=search.value.toLowerCase();
  const visible=tasks.filter(t=>t.title.toLowerCase().includes(filter));
  let first=new Date(anchor), count=1;
  if(mode==='month'){first=new Date(anchor.getFullYear(),anchor.getMonth(),1);first=shift(first,-first.getDay());count=42;}
  if(mode==='week'){first=shift(first,-first.getDay());count=7;}
  document.querySelector('#period').textContent=anchor.toLocaleDateString(undefined,{month:'long',year:'numeric',...(mode==='day'?{day:'numeric'}:{})});
  for(let i=0;i<count;i++){
    const d=shift(first,i), cell=node('div','');cell.className='calendar-cell';
    cell.append(node('strong',d.toLocaleDateString(undefined,{weekday:'short',day:'numeric'})));
    visible.filter(t=>t.due===dayKey(d)).forEach(t=>cell.append(node('p',(t.completed?'✓ ':'')+t.title)));
    grid.append(cell);
  }
  grid.classList.toggle('day-view',mode==='day');
  for(const [label,done] of [['Open',false],['Completed',true]]){
    const column=node('section','');column.append(node('h3',label));
    visible.filter(t=>t.completed===done).forEach(t=>{
      const row=node('div','');row.className='line';row.append(node('span',t.title+(t.due?' · '+t.due:'')));
      if(!done){const b=node('button','Complete');b.onclick=async()=>{try{
        const r=await fetch('/api/v1/tasks/'+t.id+'/complete',{method:'POST',headers:csrfHeaders()});
        if(!r.ok)throw Error('Could not complete task');await load();
      }catch(e){status.textContent=connectionText(e);}};row.append(b);}
      column.append(row);
    });board.append(column);
  }
}
async function load(){const r=await fetch('/api/v1/tasks');if(!r.ok)throw Error('Could not load tasks');tasks=await r.json();draw();status.textContent='';}
function move(direction){
  if(view.value==='month'){anchor=new Date(anchor.getFullYear(),anchor.getMonth()+direction,1);}
  else anchor=shift(anchor,direction*(view.value==='week'?7:1));
  draw();
}
document.querySelector('#previous').onclick=()=>move(-1);
document.querySelector('#next').onclick=()=>move(1);
view.onchange=draw;search.oninput=draw;load().catch(e=>status.textContent=connectionText(e));
