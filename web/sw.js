// Offline-first shell. HTML: network-first (fresh), fallback cache.
// Assets: network-first with cache fallback. API calls are proxied to the local engine.
const CACHE = "pu-v8";
const SHELL = ["/", "/index.html", "/assets/app.css", "/assets/app.js", "/manifest.webmanifest"];
self.addEventListener("install", e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener("activate", e => e.waitUntil(
  caches.keys().then(ks => Promise.all(ks.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim())));
self.addEventListener("fetch", e => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.pathname.startsWith("/api/")) return;
  const isDoc = e.request.mode === "navigate" || url.pathname === "/" || url.pathname.endsWith(".html");
  if (isDoc) {
    e.respondWith(fetch(e.request).then(r => {
      const copy = r.clone(); caches.open(CACHE).then(c => c.put("/index.html", copy)); return r;
    }).catch(() => caches.match("/index.html")));
    return;
  }
  // assets: network-first so code updates always land; cache is the offline fallback
  e.respondWith(fetch(e.request).then(r => {
    if (r.ok) { const copy = r.clone(); caches.open(CACHE).then(c => c.put(e.request, copy)); }
    return r;
  }).catch(() => caches.match(e.request)));
});
