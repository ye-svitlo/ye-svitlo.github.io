// спочатку мережа, а якщо її немає або вона повільна, то збережена копія
const CACHE='svitlo-10';
const SHELL=['./','index.html','data.json','addresses.json','meme.jpg','gen.jpg','bulb.jpg','candle.jpg','manifest.webmanifest','icon-192.png'];
const LIB='https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.';
const EXTRA=['map.json',LIB+'js',LIB+'css'];
self.addEventListener('install',e=>e.waitUntil(caches.open(CACHE).then(c=>c.addAll(SHELL.map(u=>new Request(u,{cache:'reload'}))).then(()=>Promise.allSettled(EXTRA.map(u=>c.add(u))))).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(caches.keys().then(k=>Promise.all(k.filter(n=>n!==CACHE).map(n=>caches.delete(n)))).then(()=>self.clients.claim())));
self.addEventListener('fetch',e=>{
  const url=new URL(e.request.url);
  const ours=url.origin===location.origin,extra=['cdnjs.cloudflare.com','api.open-meteo.com'].includes(url.hostname);
  if(e.request.method!=='GET'||!(ours||extra)||url.pathname.endsWith('.apk')||url.pathname.endsWith('version.json'))return;
  let key=ours?url.origin+url.pathname:e.request.url;
  const net=(ours?fetch(e.request.url,{cache:'no-cache'}):fetch(e.request)).then(async res=>{if(res.ok)await(await caches.open(CACHE)).put(key,res.clone());return res});
  e.waitUntil(net.catch(()=>{}));
  e.respondWith((async()=>{
    const saved=await caches.match(key);
    if(!saved)return net;
    const slow=new Promise(ok=>setTimeout(ok,4000,saved));
    return Promise.race([net.then(r=>r.ok?r:saved,()=>saved),slow]);
  })());
});
