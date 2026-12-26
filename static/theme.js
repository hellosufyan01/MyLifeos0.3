// Loaded before the page is drawn, so the chosen theme never flashes.
const themes = ['dark', 'light', 'system'];
const systemLight = matchMedia('(prefers-color-scheme: light)');
function chosenTheme() {
  try { const saved = localStorage.getItem('theme'); return themes.includes(saved) ? saved : 'dark'; }
  catch { return 'dark'; }
}
function applyTheme() {
  const theme = chosenTheme();
  const shown = theme === 'system' ? (systemLight.matches ? 'light' : 'dark') : theme;
  document.documentElement.dataset.theme = shown;
  const bar = document.querySelector('meta[name=theme-color]');
  if (bar) bar.content = shown === 'light' ? '#f4f5fb' : '#15172c';
  return shown;
}
applyTheme();
systemLight.addEventListener('change', () => { if (chosenTheme() === 'system') location.reload(); });
document.addEventListener('DOMContentLoaded', () => {
  applyTheme();
  const choice = document.querySelector('#theme-choice');
  const save = theme => {
    try { localStorage.setItem('theme', theme); } catch {}
    applyTheme();
    if (choice) choice.value = chosenTheme();
    // Charts are drawn with fixed colours, so they are drawn again.
    if (document.querySelector('canvas.chart')) location.reload();
  };
  if (choice) { choice.value = chosenTheme(); choice.addEventListener('change', () => save(choice.value)); }
  document.querySelector('#theme-switch')?.addEventListener('click', () =>
    save(document.documentElement.dataset.theme === 'light' ? 'dark' : 'light'));
});
