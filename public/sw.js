/* STEM Tutor AI — Progressive Web App Service Worker */
const CACHE_VERSION = "v2";
const SHELL_CACHE = `stem-tutor-shell-${CACHE_VERSION}`;
const ASSET_CACHE = `stem-tutor-assets-${CACHE_VERSION}`;

const PRECACHE_URLS = [
  "/offline.html",
  "/manifest.webmanifest",
  "/favicon.png",
  "/favicon.ico",
  "/pwa-assets/icon-192.png?v=2",
  "/pwa-assets/icon-512.png?v=2",
  "/pwa-assets/icon-maskable-512.png?v=2",
  "/pwa-assets/apple-touch-icon.png?v=2",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(SHELL_CACHE)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  const allowed = new Set([SHELL_CACHE, ASSET_CACHE]);
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => !allowed.has(key))
            .map((key) => caches.delete(key))
        )
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

function isStreamlitDynamicPath(pathname) {
  return (
    pathname.startsWith("/_stcore/") ||
    pathname.startsWith("/media/") ||
    pathname.startsWith("/component/") ||
    pathname.startsWith("/sw.js")
  );
}

function isStaticAssetPath(pathname) {
  return (
    pathname.startsWith("/static/") ||
    pathname.startsWith("/pwa-assets/") ||
    pathname.startsWith("/app/static/") ||
    pathname === "/manifest.webmanifest" ||
    pathname === "/manifest.json" ||
    pathname === "/favicon.png" ||
    pathname === "/favicon.ico"
  );
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isStreamlitDynamicPath(url.pathname)) return;

  // Navigation requests: Network-first so live Streamlit session loads fresh,
  // with clean offline fallback when disconnected.
  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put("/", copy));
          }
          return response;
        })
        .catch(async () => {
          const cachedOffline = await caches.match("/offline.html");
          if (cachedOffline) return cachedOffline;
          return new Response("Offline — please check your internet connection.", {
            status: 503,
            headers: { "Content-Type": "text/plain; charset=utf-8" },
          });
        })
    );
    return;
  }

  // Static JS/CSS/font/icon bundles: Cache-first with background refresh
  if (isStaticAssetPath(url.pathname)) {
    event.respondWith(
      caches.open(ASSET_CACHE).then(async (cache) => {
        const cached = await cache.match(request);
        const networkPromise = fetch(request)
          .then((response) => {
            if (response && response.ok) {
              cache.put(request, response.clone());
            }
            return response;
          })
          .catch(() => null);

        if (cached) {
          event.waitUntil(networkPromise);
          return cached;
        }
        const netResp = await networkPromise;
        return netResp || new Response("", { status: 504 });
      })
    );
  }
});
