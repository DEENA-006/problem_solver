"""ASGI entrypoint wrapping app.py with PWA routes, manifest, Service Worker, offline assets, and head injection."""

from __future__ import annotations

import gzip
import mimetypes
import re
from pathlib import Path
from typing import TYPE_CHECKING

import streamlit as st
from starlette.middleware import Middleware
from starlette.responses import FileResponse, Response
from starlette.routing import Route

if TYPE_CHECKING:
    from starlette.requests import Request
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

BASE_DIR = Path(__file__).resolve().parent
PUBLIC_DIR = BASE_DIR / "public"
VENDOR_DIR = (PUBLIC_DIR / "vendor").resolve()
ICON_DIR = (BASE_DIR / "static" / "icons").resolve()

_PWA_HEAD_INJECT = """
    <link rel="manifest" href="/manifest.webmanifest?v=6" />
    <meta name="theme-color" content="#131314" />
    <meta name="mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
    <meta name="apple-mobile-web-app-title" content="STEM Tutor" />
    <link rel="apple-touch-icon" sizes="180x180" href="/pwa-assets/apple-touch-icon.png?v=6" />
    <link rel="icon" type="image/png" sizes="64x64" href="/favicon.png?v=6" />
    <link rel="icon" type="image/png" sizes="192x192" href="/pwa-assets/icon-192.png?v=6" />
    <link rel="icon" type="image/png" sizes="512x512" href="/pwa-assets/icon-512.png?v=6" />
    <style>
      #stem-boot-splash {
        position: fixed;
        inset: 0;
        z-index: 999999;
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        gap: 12px;
        background: #131314;
        color: #E3E3E3;
        font-family: -apple-system, BlinkMacSystemFont, 'Inter', 'Segoe UI', sans-serif;
        transition: opacity 220ms ease;
      }
      #stem-boot-splash img {
        width: 56px;
        height: 56px;
        border-radius: 14px;
        object-fit: cover;
      }
      #stem-boot-splash .stem-splash-msg {
        font-size: 0.92rem;
        color: #9AA0A6;
      }
    </style>
    <script>
      (function () {
        if (window.__stemPwaBootstrapped) return;
        window.__stemPwaBootstrapped = true;
        window.__pwaDeferredPrompt = null;
        window.__pwaInstalled =
          (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
          Boolean(window.navigator.standalone);

        // Pin STEM favicon if Streamlit React momentarily resets shortcut icon to ./favicon.png
        try {
          var headObs = new MutationObserver(function () {
            var sc = document.querySelector("link[rel='shortcut icon']");
            if (sc && (sc.getAttribute("href") === "./favicon.png" || sc.getAttribute("href") === "/favicon.png")) {
              sc.setAttribute("href", "/favicon.png?v=6");
            }
          });
          if (document.head) {
            headObs.observe(document.head, { childList: true, subtree: true, attributes: true, attributeFilter: ["href"] });
          }
        } catch (_) {}

        window.addEventListener("beforeinstallprompt", function (event) {
          event.preventDefault();
          window.__pwaDeferredPrompt = event;
          window.dispatchEvent(new CustomEvent("pwa-prompt-available"));
        });

        window.addEventListener("appinstalled", function () {
          window.__pwaDeferredPrompt = null;
          window.__pwaInstalled = true;
          window.dispatchEvent(new CustomEvent("pwa-installed"));
        });

        function hideSplashWhenReady() {
          var splash = document.getElementById("stem-boot-splash");
          if (!splash) return;
          var hasApp = document.querySelector("[data-testid='stApp']");
          if (hasApp) {
            splash.style.opacity = "0";
            setTimeout(function () {
              if (splash.parentNode) splash.parentNode.removeChild(splash);
            }, 240);
          }
        }

        document.addEventListener("DOMContentLoaded", function () {
          var root = document.getElementById("root");
          if (root) {
            var obs = new MutationObserver(hideSplashWhenReady);
            obs.observe(root, { childList: true, subtree: true });
          }
          setInterval(hideSplashWhenReady, 250);
          setTimeout(function () {
            var splash = document.getElementById("stem-boot-splash");
            if (splash && splash.parentNode) splash.parentNode.removeChild(splash);
          }, 12000);
        });

        if ("serviceWorker" in navigator) {
          window.addEventListener("load", function () {
            navigator.serviceWorker
              .register("/sw.js", { scope: "/" })
              .then(function (reg) {
                reg.addEventListener("updatefound", function () {
                  var nw = reg.installing;
                  if (!nw) return;
                  nw.addEventListener("statechange", function () {
                    if (nw.state === "installed" && navigator.serviceWorker.controller) {
                      nw.postMessage({ type: "SKIP_WAITING" });
                    }
                  });
                });
              })
              .catch(function () {});
          });
        }
      })();
    </script>
"""

_BOOT_SPLASH_HTML = """
    <div id="stem-boot-splash" role="status" aria-live="polite">
      <img src="/pwa-assets/icon-192.png?v=6" alt="STEM Tutor" />
      <div class="stem-splash-msg">Waking up STEM Tutor, this can take a moment…</div>
    </div>
"""


def _inject_pwa_head(html_bytes: bytes) -> bytes:
    """Inject PWA manifest, meta tags, splash preloader, and SW registration into root HTML."""
    html_text = html_bytes.decode("utf-8", errors="replace")
    if 'rel="manifest"' in html_text:
        return html_bytes

    html_text = re.sub(
        r"<title>.*?</title>",
        "<title>STEM Tutor — AI Learning Studio</title>",
        html_text,
        count=1,
        flags=re.IGNORECASE | re.DOTALL,
    )
    html_text = re.sub(
        r'<link[^>]+rel=["\'](?:shortcut\s+)?icon["\'][^>]*>',
        '<link rel="shortcut icon" type="image/png" href="/favicon.png?v=6" />',
        html_text,
        flags=re.IGNORECASE,
    )

    if "</head>" in html_text:
        html_text = html_text.replace("</head>", f"{_PWA_HEAD_INJECT}\n  </head>", 1)
    else:
        html_text = f"{_PWA_HEAD_INJECT}\n{html_text}"

    if "<body>" in html_text and "stem-boot-splash" not in html_text:
        html_text = html_text.replace("<body>", f"<body>\n{_BOOT_SPLASH_HTML}", 1)

    return html_text.encode("utf-8")


class PWAHtmlMiddleware:
    """Pure ASGI middleware that enriches the root HTML shell with PWA metadata."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET")
        if path in ("/static/favicon.png", "/app/static/favicon.png") and method in ("GET", "HEAD"):
            favicon_path = ICON_DIR / "favicon.png"
            if favicon_path.is_file():
                body = b"" if method == "HEAD" else favicon_path.read_bytes()
                await send(
                    {
                        "type": "http.response.start",
                        "status": 200,
                        "headers": [
                            (b"content-type", b"image/png"),
                            (b"cache-control", b"no-cache, must-revalidate"),
                        ],
                    }
                )
                await send({"type": "http.response.body", "body": body})
                return

        if method != "GET" or path not in ("/", "", "/index.html"):
            await self.app(scope, receive, send)
            return

        response_started = False
        status_code = 200
        raw_headers: list[tuple[bytes, bytes]] = []
        body_chunks: list[bytes] = []
        should_transform = False

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started, status_code, raw_headers, should_transform
            if message["type"] == "http.response.start":
                status_code = message["status"]
                raw_headers = list(message.get("headers", []))
                ctype = ""
                for k, v in raw_headers:
                    if k.lower() == b"content-type":
                        ctype = v.decode("latin-1").lower()
                        break
                should_transform = status_code == 200 and "text/html" in ctype
                if not should_transform:
                    response_started = True
                    await send(message)
            elif message["type"] == "http.response.body":
                if not should_transform:
                    await send(message)
                    return

                chunk = message.get("body", b"")
                if chunk:
                    body_chunks.append(chunk)

                if message.get("more_body", False):
                    return

                full_body = b"".join(body_chunks)
                is_gzip = any(
                    k.lower() == b"content-encoding" and b"gzip" in v.lower()
                    for k, v in raw_headers
                )
                if is_gzip:
                    try:
                        full_body = gzip.decompress(full_body)
                    except OSError:
                        pass

                transformed = _inject_pwa_head(full_body)
                new_headers = [
                    (k, v)
                    for k, v in raw_headers
                    if k.lower() not in (b"content-length", b"content-encoding")
                ]
                new_headers.append((b"content-length", str(len(transformed)).encode("ascii")))

                if not response_started:
                    response_started = True
                    await send(
                        {
                            "type": "http.response.start",
                            "status": status_code,
                            "headers": new_headers,
                        }
                    )
                await send(
                    {
                        "type": "http.response.body",
                        "body": transformed,
                        "more_body": False,
                    }
                )

        await self.app(scope, receive, send_wrapper)


async def serve_manifest(_request: Request) -> FileResponse:
    return FileResponse(
        PUBLIC_DIR / "manifest.webmanifest",
        media_type="application/manifest+json",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_service_worker(_request: Request) -> FileResponse:
    return FileResponse(
        PUBLIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={
            "Cache-Control": "no-cache",
            "Service-Worker-Allowed": "/",
        },
    )


async def serve_offline(_request: Request) -> FileResponse:
    return FileResponse(
        PUBLIC_DIR / "offline.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_waking(_request: Request) -> FileResponse:
    return FileResponse(
        PUBLIC_DIR / "waking.html",
        media_type="text/html; charset=utf-8",
        headers={"Cache-Control": "no-cache"},
    )


async def serve_favicon_png(_request: Request) -> FileResponse:
    return FileResponse(
        ICON_DIR / "favicon.png",
        media_type="image/png",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


async def serve_favicon_ico(_request: Request) -> FileResponse:
    return FileResponse(
        ICON_DIR / "favicon.ico",
        media_type="image/x-icon",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


async def _serve_named_icon(filename: str) -> Response:
    target = (ICON_DIR / filename).resolve()
    if not target.is_file() or not target.is_relative_to(ICON_DIR):
        return Response("Not found", status_code=404)
    return FileResponse(
        target,
        media_type="image/png",
        headers={"Cache-Control": "no-cache, must-revalidate"},
    )


async def serve_pwa_icon(request: Request) -> Response:
    return await _serve_named_icon(request.path_params.get("filename", ""))


async def serve_apple_touch_icon(_request: Request) -> Response:
    return await _serve_named_icon("apple-touch-icon.png")


async def serve_icon_192(_request: Request) -> Response:
    return await _serve_named_icon("icon-192.png")


async def serve_icon_512(_request: Request) -> Response:
    return await _serve_named_icon("icon-512.png")


async def serve_icon_maskable_512(_request: Request) -> Response:
    return await _serve_named_icon("icon-maskable-512.png")


async def serve_vendor_asset(request: Request) -> Response:
    filepath = request.path_params.get("filepath", "")
    target = (VENDOR_DIR / filepath).resolve()
    if not target.is_file() or not target.is_relative_to(VENDOR_DIR):
        return Response("Not found", status_code=404)
    media_type, _ = mimetypes.guess_type(str(target))
    if target.suffix == ".woff2":
        media_type = "font/woff2"
    return FileResponse(
        target,
        media_type=media_type or "application/octet-stream",
        headers={"Cache-Control": "public, max-age=86400"},
    )


app = st.App(
    str(BASE_DIR / "app.py"),
    routes=[
        Route("/favicon.png", serve_favicon_png, methods=["GET"]),
        Route("/favicon.ico", serve_favicon_ico, methods=["GET"]),
        Route("/apple-touch-icon.png", serve_apple_touch_icon, methods=["GET"]),
        Route("/apple-touch-icon-precomposed.png", serve_apple_touch_icon, methods=["GET"]),
        Route("/icon-192.png", serve_icon_192, methods=["GET"]),
        Route("/icon-512.png", serve_icon_512, methods=["GET"]),
        Route("/icon-maskable-512.png", serve_icon_maskable_512, methods=["GET"]),
        Route("/manifest.webmanifest", serve_manifest, methods=["GET"]),
        Route("/manifest.json", serve_manifest, methods=["GET"]),
        Route("/sw.js", serve_service_worker, methods=["GET"]),
        Route("/offline.html", serve_offline, methods=["GET"]),
        Route("/waking.html", serve_waking, methods=["GET"]),
        Route("/pwa-assets/{filename:path}", serve_pwa_icon, methods=["GET"]),
        Route("/vendor/{filepath:path}", serve_vendor_asset, methods=["GET"]),
    ],
    middleware=[Middleware(PWAHtmlMiddleware)],
)

if __name__ == "__main__":
    app.run()
