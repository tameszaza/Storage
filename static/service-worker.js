const CACHE_NAME = "tamestorage-shell-v2";
const CORE = ["/static/css/styles.css", "/static/js/app.js"];
self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE_NAME).then((cache) => cache.addAll(CORE)).catch(() => null));
  self.skipWaiting();
});
self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((key) => key.startsWith("tamestorage-shell-") && key !== CACHE_NAME).map((key) => caches.delete(key)))));
  self.clients.claim();
});
self.addEventListener("fetch", (event) => {
  const request = event.request;
  // Downloads must fail normally offline, never receive the shell CSS fallback.
  if (new URL(request.url).pathname === "/goodnotes/download-for-ipad") return;
  if (new URL(request.url).pathname.startsWith("/admin/chat-archive")) return;
  if (request.method !== "GET" || new URL(request.url).origin !== location.origin) return;
  // Cache fallback must match the requested asset, never return CSS as JSON/HTML.
  event.respondWith(fetch(request).catch(async () => {
    const cached = await caches.match(request);
    if (cached) return cached;
    return Response.error();
  }));
});
