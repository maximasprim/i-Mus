/* Service worker for shop storefronts.
 * Deliberately small and safe: it never stores pages, prices, stock, accounts or orders, so nothing private or out of date can be
 * shown from a cache. It does two things:
 *   1. when a page cannot be fetched (no network), show a friendly offline page instead of the browser's error;
 *   2. keep the app's own build files (names contain a hash, so they never go stale) so the shell loads fast.
 */
const VERSION = "v1";
const SHELL = `shell-${VERSION}`;
const OFFLINE = "/offline.html";

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll([OFFLINE, "/icons/icon-192.png"])).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith("shell-") && k !== SHELL).map((k) => caches.delete(k)))).then(() => self.clients.claim()),
  );
});

self.addEventListener("fetch", (event) => {
  const req = event.request;
  if (req.method !== "GET") return; // forms, checkout and payments always go straight to the network
  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  if (url.pathname.startsWith("/_next/static/") || url.pathname.startsWith("/icons/")) {
    event.respondWith(
      caches.open(SHELL).then(async (cache) => {
        const hit = await cache.match(req);
        if (hit) return hit;
        const res = await fetch(req);
        if (res.ok) cache.put(req, res.clone());
        return res;
      }),
    );
    return;
  }

  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE).then((r) => r || new Response("You are offline.", { status: 503, headers: { "Content-Type": "text/plain" } }))));
  }
});
