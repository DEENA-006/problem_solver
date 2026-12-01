/* STEM Tutor AI — Progressive Web App Service Worker */
const CACHE_VERSION = "v6";
const SHELL_CACHE = `stem-tutor-shell-${CACHE_VERSION}`;
const ASSET_CACHE = `stem-tutor-assets-${CACHE_VERSION}`;

const PRECACHE_URLS = [
  "/offline.html",
  "/waking.html",
  "/manifest.webmanifest?v=6",
  "/favicon.png",
  "/favicon.ico",
  "/pwa-assets/icon-192.png?v=6",
  "/pwa-assets/icon-512.png?v=6",
  "/pwa-assets/icon-maskable-512.png?v=6",
  "/pwa-assets/apple-touch-icon.png?v=6",
  "/vendor/katex/katex.min.css",
  "/vendor/katex/katex.min.js",
  "/vendor/katex/auto-render.min.js",
  "/vendor/katex/fonts/KaTeX_AMS-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Caligraphic-Bold.woff2",
  "/vendor/katex/fonts/KaTeX_Caligraphic-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Fraktur-Bold.woff2",
  "/vendor/katex/fonts/KaTeX_Fraktur-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Main-Bold.woff2",
  "/vendor/katex/fonts/KaTeX_Main-BoldItalic.woff2",
  "/vendor/katex/fonts/KaTeX_Main-Italic.woff2",
  "/vendor/katex/fonts/KaTeX_Main-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Math-BoldItalic.woff2",
  "/vendor/katex/fonts/KaTeX_Math-Italic.woff2",
  "/vendor/katex/fonts/KaTeX_SansSerif-Bold.woff2",
  "/vendor/katex/fonts/KaTeX_SansSerif-Italic.woff2",
  "/vendor/katex/fonts/KaTeX_SansSerif-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Script-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Size1-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Size2-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Size3-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Size4-Regular.woff2",
  "/vendor/katex/fonts/KaTeX_Typewriter-Regular.woff2",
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

function isManifestOrIconPath(pathname) {
  return (
    pathname === "/manifest.webmanifest" ||
    pathname === "/manifest.json" ||
    pathname === "/favicon.png" ||
    pathname === "/static/favicon.png" ||
    pathname === "/app/static/favicon.png" ||
    pathname === "/favicon.ico" ||
    pathname === "/apple-touch-icon.png" ||
    pathname === "/icon-192.png" ||
    pathname === "/icon-512.png"
  );
}

function isStaticAssetPath(pathname) {
  return (
    pathname.startsWith("/static/") ||
    pathname.startsWith("/pwa-assets/") ||
    pathname.startsWith("/app/static/") ||
    pathname.startsWith("/vendor/")
  );
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (isStreamlitDynamicPath(url.pathname)) return;

  // Network-first for manifest & root favicons so browser PWA install icon always stays current
  if (isManifestOrIconPath(url.pathname)) {
    event.respondWith(
      fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(ASSET_CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => caches.match(request).then((c) => c || Response.error()))
    );
    return;
  }

  // Allow direct navigation to offline/waking pages without loop
  if (url.pathname === "/offline.html" || url.pathname === "/waking.html") {
    event.respondWith(
      caches.match(url.pathname).then((cached) => cached || fetch(request))
    );
    return;
  }

  // Navigation requests: Network-first with timeout -> waking screen on sleeping 5xx/slow boot, offline reader when disconnected
  if (request.mode === "navigate") {
    event.respondWith(
      (async () => {
        if (!self.navigator.onLine) {
          return (await caches.match("/offline.html")) || Response.error();
        }
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 7000);
        try {
          const response = await fetch(request, { signal: controller.signal });
          clearTimeout(timer);
          if (response && response.status >= 502) {
            return (await caches.match("/waking.html")) || response;
          }
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put("/", copy));
          }
          return response;
        } catch (err) {
          clearTimeout(timer);
          if (err && err.name === "AbortError" && self.navigator.onLine) {
            return (await caches.match("/waking.html")) || (await caches.match("/offline.html"));
          }
          return (
            (await caches.match("/offline.html")) ||
            new Response("Offline — please check your internet connection.", {
              status: 503,
              headers: { "Content-Type": "text/plain; charset=utf-8" },
            })
          );
        }
      })()
    );
    return;
  }

  // Static JS/CSS/font/icon/KaTeX bundles: Cache-first with background refresh
  if (isStaticAssetPath(url.pathname)) {
    event.respondWith(
      caches.open(ASSET_CACHE).then(async (cache) => {
        const cached = (await cache.match(request)) || (await caches.match(request));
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
