const colour = name => getComputedStyle(document.documentElement).getPropertyValue(name).trim();
const csrfToken = document.querySelector('meta[name=csrf-token]')?.content || '';
function csrfHeaders(extra) { return {'X-CSRF-Token': csrfToken, ...extra}; }
function message(text) {
  const n = document.querySelector('#notice');
  n.textContent = text; n.classList.add('visible');
  setTimeout(() => n.classList.remove('visible'), 3500);
}
const savedNotice = sessionStorage.getItem('notice');
if (savedNotice) { sessionStorage.removeItem('notice'); message(savedNotice); }
function toggleMenu(open = !document.body.classList.contains('open')) {
  document.body.classList.toggle('open', open);
  const button = document.querySelector('.menu-button');
  button.setAttribute('aria-expanded', open);
  if (open) document.querySelector('#sidebar a').focus(); else button.focus();
}
document.addEventListener('click', event => {
  if (document.body.classList.contains('open') && !event.target.closest('aside, .menu-button')) {
    toggleMenu(false);
  }
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && document.body.classList.contains('open')) toggleMenu(false);
});
document.addEventListener('submit', async event => {
  const form = event.target;
  if (!form.matches('[data-ajax]')) return;
  event.preventDefault();
  const question = event.submitter?.dataset.confirm || form.dataset.confirm;
  if (question && !confirm(question)) return;
  if (form.getAttribute('aria-busy')) return;  // Already being saved.
  try {
    // The pressed button is included, because some forms have several.
    const body=new FormData(form);
    if (event.submitter?.name) body.set(event.submitter.name, event.submitter.value);
    form.setAttribute('aria-busy', 'true');
    if(form.dataset.recordKey) {
      const record=document.querySelector('#record-'+form.dataset.recordKey+'-'+form.dataset.recordId);
      if(record) body.set('_expected',record.textContent);
    }
    const change = formChange(form, body);
    if (change) {
      if (await submitChange(change)) {
        if (change.done) sessionStorage.setItem('notice', change.done);
        location.reload();
      } else { form.closest('dialog')?.close(); formChanged = false; form.removeAttribute('aria-busy'); }
      return;
    }
    const response = await fetch(form.getAttribute('action'), {method:'POST', body, headers:csrfHeaders()});
    if (response.status === 401) { location.href = '/login'; return; }
    const result = await response.json();
    if (!response.ok) throw Error(result.error || 'Could not save.');
    if (form.getAttribute('action').endsWith('/delete-account')) forgetChanges();
    if (result.message) sessionStorage.setItem('notice', result.message);
    location.reload();
  } catch (error) { form.removeAttribute('aria-busy'); message(connectionText(error)); }
});
document.addEventListener('click', event => {
  const button = event.target.closest('#widget-order [data-move]');
  if (!button) return;
  const row = button.closest('.line'), up = button.dataset.move === '-1';
  const other = up ? row.previousElementSibling : row.nextElementSibling;
  if (!other || !other.querySelector('[data-move]')) return;
  if (up) other.before(row); else other.after(row);
  formChanged = true;
  button.focus();
  message(row.textContent.trim().replace(/[↑↓\s]+$/, '') + ' moved ' + (up ? 'up.' : 'down.') + ' Save to keep this order.');
});
// fetch reports every network failure as a TypeError with technical wording.
function connectionText(error) {
  return error instanceof TypeError ? 'No connection. This was not confirmed as saved, so check it when you reconnect.' : error.message;
}
function openForm(key) {
  const form = document.querySelector('#form-' + key);
  form.reset(); form.action = '/record/' + key;
  form.closest('dialog').showModal();
}
function editRecord(key, id) {
  const record = JSON.parse(document.querySelector('#record-' + key + '-' + id).textContent);
  const form = document.querySelector('#form-' + key);
  form.reset(); form.action = '/record/' + key + '/' + id;
  for (const input of form.elements) {
    if (!input.name) continue;
    if (input.type === 'checkbox') input.checked = !!record[input.name];
    else input.value = record[input.name] ?? '';
  }
  form.elements._expected.value=JSON.stringify(record);
  form.closest('dialog').showModal();
}
let currentHabit;
async function goalHistory(id) {
  const dialog=document.querySelector('#goal-history'), list=document.querySelector('#goal-history-list');
  list.textContent='Loading…'; dialog.showModal();
  try {
    const records=await (await fetch('/goal-history/'+id)).json();
    list.replaceChildren();
    if (!records.length) list.textContent='No progress changes recorded.';
    for (const record of records) {
      const line=document.createElement('p');
      line.textContent=record.day.slice(0,10)+' · '+record.progress+'%'; list.append(line);
    }
  } catch { list.textContent='Could not load progress history.'; }
}
let calendarMonth = new Date();
let calendarRecords = {};
function localDate(year, month, day) {
  return year + '-' + String(month+1).padStart(2,'0') + '-' + String(day).padStart(2,'0');
}
function drawCalendar() {
  const year = calendarMonth.getFullYear(), month = calendarMonth.getMonth();
  document.querySelector('#month-label').textContent = calendarMonth.toLocaleDateString(undefined,{month:'long',year:'numeric'});
  const grid = document.querySelector('#habit-calendar');
  grid.replaceChildren();
  for (const name of ['Su','Mo','Tu','We','Th','Fr','Sa']) {
    const label = document.createElement('small'); label.textContent = name; grid.append(label);
  }
  for (let i=0;i<new Date(year,month,1).getDay();i++) grid.append(document.createElement('span'));
  for (let day=1;day<=new Date(year,month+1,0).getDate();day++) {
    const key=localDate(year,month,day), button=document.createElement('button');
    button.type='button'; button.textContent=day;
    if (key in calendarRecords) button.className=calendarRecords[key] ? 'checked' : 'missed';
    button.title=key + (key in calendarRecords ? (calendarRecords[key] ? ' Completed' : ' Missed') : ' Unrecorded');
    button.onclick=()=>{document.querySelector('#history-form [name=day]').value=key;};
    grid.append(button);
  }
}
function changeMonth(delta) {
  calendarMonth = new Date(calendarMonth.getFullYear(),calendarMonth.getMonth()+delta,1);
  drawCalendar();
}
async function historyView(id) {
  currentHabit = id;
  const list = document.querySelector('#history-list');
  list.textContent = 'Loading…';
  document.querySelector('#history').showModal();
  try {
    const data = await (await fetch('/history/' + id)).json();
    calendarMonth = new Date();
    calendarRecords = Object.fromEntries(data.map(item=>[item.day,item.completed]));
    drawCalendar();
    list.replaceChildren();
    if (!data.length) list.textContent = 'No check-ins yet.';
    for (const item of data) {
      const line = document.createElement('p');
      line.textContent = item.day + (item.completed ? ' · Completed' : ' · Missed');
      list.append(line);
    }
  } catch { list.textContent = 'Could not load history.'; }
}
document.addEventListener('submit', async event => {
  if (event.target.id !== 'history-form') return;
  event.preventDefault(); event.stopImmediatePropagation();
  try {
    const response = await fetch('/check/' + currentHabit, {method:'POST', body:new FormData(event.target), headers:csrfHeaders()});
    if (!response.ok) throw Error('Could not update check-in.');
    location.reload();
  } catch (error) { message(connectionText(error)); }
}, true);
const buckets = document.querySelector('#buckets');
if (buckets) {
  const values = JSON.parse(buckets.textContent);
  document.querySelectorAll('.chart').forEach(canvas => {
    const data = values.map(v => v[canvas.dataset.key]);
    if (window.Chart) {
      new Chart(canvas, {type:'bar', data:{labels:values.map(v=>v.label),datasets:[{data,backgroundColor:colour('--chart'),borderRadius:5}]}, options:{plugins:{legend:{display:false}},scales:{x:{ticks:{color:colour('--muted')}},y:{beginAtZero:true,ticks:{color:colour('--muted')}}}}});
      return;
    }
    const ctx = canvas.getContext('2d');
    canvas.width = 600; canvas.height = 230;
    const max = Math.max(1, ...data), step = 550 / data.length;
    ctx.font = '12px sans-serif'; ctx.fillStyle = colour('--muted');
    data.forEach((v,i) => {
      const height = v/max*165, x = 25+i*step;
      ctx.fillStyle = colour('--chart'); ctx.fillRect(x,190-height, Math.max(2,step-5),height);
      if (data.length <= 12 || i % 5 === 0) {ctx.fillStyle=colour('--muted');ctx.fillText(values[i].label,x,210);}
    });
  });
}

const revisionMeta=document.querySelector('meta[name=mylife-revision]');
const updateButton=document.querySelector('#updates-available');
let formChanged=false, revisionCheckRunning=false, leaving=false;
// Reloading now would cancel the page the person is on their way to.
window.addEventListener('beforeunload',()=>{leaving=true;});
document.addEventListener('input',()=>{formChanged=true;});
document.addEventListener('change',()=>{formChanged=true;});
if(updateButton) updateButton.onclick=()=>location.reload();
async function checkForUpdates() {
  if(!revisionMeta || document.hidden || revisionCheckRunning) return;
  revisionCheckRunning=true;
  try {
    const response=await fetch('/api/v1/revision',{headers:{'X-Background':'1'}});
    if(!response.ok && response.status!==401) return;
    // A signed-out tab reloads to the sign-in page, keeping any unsaved draft.
    if(response.status===401 || String((await response.json()).version)!==revisionMeta.content) {
      if(formChanged || leaving || document.querySelector('dialog[open]')) updateButton.hidden=false;
      else location.reload();
    }
  } catch {} finally {revisionCheckRunning=false;}
}
setInterval(checkForUpdates,15000);
document.addEventListener('visibilitychange',checkForUpdates);



document.addEventListener('change', event => {
  const bar = event.target.form;
  if (!event.target.matches('.pick input') || !bar) return;
  const count = [...bar.elements].filter(e => e.name === 'ids' && e.checked).length;
  bar.hidden = !count;
  bar.querySelector('output').textContent = count + ' selected';
});
// Buttons name their action, because the pages allow no script inside the HTML.
const ACTIONS = {
  add: () => document.querySelector('#add-menu').showModal(),
  menu: () => toggleMenu(),
  close: button => button.closest('dialog').close(),
  new: button => openForm(button.dataset.key),
  edit: button => editRecord(button.dataset.key, button.dataset.id),
  'habit-history': button => historyView(Number(button.dataset.id)),
  'goal-history': button => goalHistory(Number(button.dataset.id)),
  earlier: () => changeMonth(-1),
  later: () => changeMonth(1)
};
document.addEventListener('click', event => {
  const button = event.target.closest('[data-do]');
  if (button) ACTIONS[button.dataset.do](button);
});
document.addEventListener('DOMContentLoaded', () => {
  const wanted = document.querySelector('#open-form');
  if (wanted) openForm(wanted.dataset.key);
});
