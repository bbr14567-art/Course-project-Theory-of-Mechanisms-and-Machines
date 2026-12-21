const CACHE = "tmm-pyodide-v1";

self.addEventListener("install", (e) => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (e) => {
  if (!e.request.url.includes("cdn.jsdelivr.net")) return;
  e.respondWith(
    caches.match(e.request).then((hit) =>
      hit || fetch(e.request).then((resp) => {
        const copy = resp.clone();
        caches.open(CACHE)
          .then((c) => c.put(e.request, copy))
          .catch(() => {});
        return resp;
      })
    )
  );
});