const CACHE='mylife-static-v4';
const ASSETS=['/static/offline.html','/static/style.css','/static/details.css','/static/theme.js',
  '/static/offline.js','/static/offline-page.js','/static/app-icon.svg'];
self.addEventListener('install',event=>{
  self.skipWaiting();
  event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(ASSETS)));
});
self.addEventListener('activate',event=>event.waitUntil(
  caches.keys().then(names=>Promise.all(names.filter(name=>name.startsWith('mylife-') && name!==CACHE)
    .map(name=>caches.delete(name)))).then(()=>self.clients.claim())
));
self.addEventListener('fetch',event=>{
  const url=new URL(event.request.url);
  if(event.request.method!=='GET' || url.origin!==self.location.origin)return;
  if(event.request.mode==='navigate'){
    event.respondWith(fetch(event.request).catch(()=>caches.match('/static/offline.html')));
  } else if(ASSETS.includes(url.pathname)){
    // Network first, so updated styles arrive. The cache is for being offline.
    event.respondWith(fetch(event.request).then(response=>{
      if(response.ok){
        const copy=response.clone();
        event.waitUntil(caches.open(CACHE).then(cache=>cache.put(url.pathname,copy)));
      }
      return response;
    }).catch(()=>caches.match(url.pathname)));
  }
});
