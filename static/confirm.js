// The token arrives after "#", which browsers never send to the server. A
// button is used because mail scanners open links by themselves.
if (location.hash.length > 1) {
  document.querySelector('#confirm-token').value = location.hash.slice(1);
  document.querySelector('#confirm-form').hidden = false;
  document.querySelector('#confirm-waiting').hidden = true;
  history.replaceState(null, '', location.pathname);
}
