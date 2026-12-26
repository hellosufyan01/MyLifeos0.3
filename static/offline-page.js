// The page shown when the server cannot be reached.
const types = recordTypes();
const choice = document.querySelector('#kind'), form = document.querySelector('#offline-form');
const status = document.querySelector('#status'), today = new Date();
const day = [today.getFullYear(), String(today.getMonth() + 1).padStart(2, '0'), String(today.getDate()).padStart(2, '0')].join('-');
let typed = false;

function fieldInput(name, spec) {
  const label = document.createElement('label');
  label.textContent = spec.label;
  const input = document.createElement(spec.kind === 'select' ? 'select' : spec.kind === 'textarea' ? 'textarea' : 'input');
  if (spec.kind === 'select') input.append(new Option('Select', ''), ...spec.choices.map(value => new Option(value, value)));
  else if (input.tagName === 'INPUT') {
    const number = ['number', 'money', 'percent', 'rating'].includes(spec.kind);
    input.type = number ? 'number' : spec.kind === 'optional_date' ? 'date' : spec.kind;
    if (spec.kind === 'money') { input.step = '0.01'; input.min = '0.01'; input.required = true; }
    else if (number) input.min = spec.kind === 'rating' ? 1 : 0;
    if (spec.kind === 'percent') input.max = 100;
    if (spec.kind === 'rating') input.max = 5;
    if (spec.kind === 'date') input.value = day;
    if (spec.kind === 'month') input.value = day.slice(0, 7);
  }
  input.name = name;
  input.required ||= name === 'title' || (name === 'name' && choice.value === 'habits');
  label.append(input);
  return label;
}
function drawForm() {
  form.querySelector('#fields').replaceChildren(...Object.entries(types[choice.value].fields).map(([name, spec]) => fieldInput(name, spec)));
  typed = false;
}
if (account && Object.keys(types).length) {
  choice.append(...Object.entries(types).map(([key, spec]) => new Option(spec.label, key)));
  choice.onchange = drawForm;
  drawForm();
  form.hidden = false;
} else status.textContent = 'You are offline. Sign in once while connected, and you can add records here next time.';
form.addEventListener('input', () => { typed = true; });
form.addEventListener('submit', event => {
  event.preventDefault();
  const values = Object.fromEntries(new FormData(form)), kind = choice.value;
  try {
    queueChange({path: 'records/' + kind, label: `New · ${typeName(kind)} · ${values.title || values.name || ''}`,
      body: {values, operation_id: newId()}});
    drawForm();
    status.textContent = 'Saved on this device. It will be sent when you reconnect.';
  } catch (error) { status.textContent = error.message; }
});
async function reconnect() {
  try { if (!(await fetch('/health')).ok) return; } catch { return; }
  if (typed) status.textContent = 'You are connected again. Save this record, then choose Try again.';
  else location.reload();
}
document.querySelector('#retry').onclick = () => location.reload();
window.addEventListener('online', reconnect);
setInterval(reconnect, 5000);
