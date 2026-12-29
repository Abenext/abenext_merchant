/* Deliberately limited to the public install launcher, never ERP or API requests. */
const CACHE="aripay-launcher-v1";
const PAGE="/aripay-call/";
const STATIC=["/assets/abenext_merchant/voice/launcher.css","/assets/abenext_merchant/voice/launcher.js","/assets/abenext_merchant/voice/icon.svg"];
self.addEventListener("install",event=>event.waitUntil((async()=>{
  const cache=await caches.open(CACHE);
  await cache.addAll([PAGE,...STATIC]);
  await self.skipWaiting();
})()));
self.addEventListener("activate",event=>event.waitUntil((async()=>{
  for(const key of await caches.keys())if(key.startsWith("aripay-launcher-")&&key!==CACHE)await caches.delete(key);
  await self.clients.claim();
})()));
self.addEventListener("fetch",event=>{
  const request=event.request,url=new URL(request.url);
  if(request.method!=="GET"||url.origin!==self.location.origin||url.search)return;
  if(request.mode==="navigate"&&url.pathname===PAGE){
    event.respondWith(fetch(request).catch(()=>caches.match(PAGE)));return;
  }
  if(STATIC.includes(url.pathname))event.respondWith(caches.match(request).then(hit=>hit||fetch(request)));
});
