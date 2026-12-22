/* Dirhami's service worker: lets the app install on a phone and open without a connection.
 * It never stores anything from /api/ (findings, documents, accounts) and never answers for it:
 * financial data always comes from the server, live. It keeps only the app's own files
 * (page, script, styles, fonts, icons, translations), fetched fresh when online. */
const CACHE = "dirhami-shell-v14";
const SHELL = ["/app", "/app.js", "/styles.css", "/img/icon.svg", "/img/icon-192.png", "/i18n/en.json", "/i18n/ar.json", "/fonts/IBMPlexSans.ttf"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(SHELL)).catch(() => {}).then(() => self.skipWaiting()));
});
self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim()));
});

const isShell = (u) => u.origin === self.location.origin && !u.pathname.startsWith("/api/") && !u.pathname.startsWith("/media/")
  && (/\.(js|css|json|ttf|svg|png|webmanifest)$/.test(u.pathname));

self.addEventListener("fetch", (e) => {
  const req = e.request;
  if (req.method !== "GET") return;
  const u = new URL(req.url);
  if (u.origin !== self.location.origin || u.pathname.startsWith("/api/") || u.pathname.startsWith("/media/")) return;
  if (req.mode === "navigate") {
    // Pages: always the network; without a connection, the app's page from the cache.
    e.respondWith(fetch(req).catch(() => caches.match("/app")));
    return;
  }
  if (!isShell(u)) return;
  // App files: the network first so an update shows at once; the cache when offline.
  e.respondWith(fetch(req).then((res) => {
    if (res.ok) { const copy = res.clone(); caches.open(CACHE).then((c) => c.put(req, copy)); }
    return res;
  }).catch(() => caches.match(req)));
});
