// The reset token arrives after "#", which browsers never send to the server.
const field = document.querySelector('#reset-token');
if (location.hash.length > 1) {
  field.value = location.hash.slice(1);
  history.replaceState(null, '', location.pathname);
}
