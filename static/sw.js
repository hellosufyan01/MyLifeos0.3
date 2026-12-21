const CACHE='mylife-static-v1';
const ASSETS=['/static/offline.html','/static/style.css','/static/details.css','/static/app-icon.svg'];
self.addEventListener('install',event=>event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(ASSETS))));
self.addEventListener('fetch',event=>{
  const url=new URL(event.request.url);
  if(event.request.method!=='GET' || url.origin!==self.location.origin)return;
  if(event.request.mode==='navigate'){
    event.respondWith(fetch(event.request).catch(()=>caches.match('/static/offline.html')));
  } else if(ASSETS.includes(url.pathname)){
    event.respondWith(caches.match(event.request).then(hit=>hit||fetch(event.request)));
  }
});

