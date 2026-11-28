"""ASGI entrypoint wrapping app.py with PWA routes, manifest, Service Worker, and head injection."""

from __future__ import annotations

import gzip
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
ICON_DIR = (BASE_DIR / "static" / "icons").resolve()

_PWA_HEAD_INJECT = """
    <link rel="manifest" href="/manifest.webmanifest" />
    <meta name="theme-color" content="#131314" />
    <meta name="mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-capable" content="yes" />
    <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
    <meta name="apple-mobile-web-app-title" content="STEM Tutor" />
    <link rel="apple-touch-icon" sizes="180x180" href="/pwa-assets/apple-touch-icon.png?v=2" />
    <link rel="icon" type="image/png" sizes="64x64" href="/favicon.png?v=2" />
    <link rel="icon" type="image/png" sizes="192x192" href="/pwa-assets/icon-192.png?v=2" />
    <link rel="icon" type="image/png" sizes="512x512" href="/pwa-assets/icon-512.png?v=2" />
    <script>
      (function () {
        if (window.__stemPwaBootstrapped) return;
        window.__stemPwaBootstrapped = true;
        window.__pwaDeferredPrompt = null;
        window.__pwaInstalled =
          (window.matchMedia && window.matchMedia("(display-mode: standalone)").matches) ||
          Boolean(window.navigator.standalone);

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


def _inject_pwa_head(html_bytes: bytes) -> bytes:
    """Inject PWA manifest, meta tags, and SW registration into root HTML."""
    html_text = html_bytes.decode("utf-8", errors="replace")
    if 'rel="manifest"' in html_text:
        return html_bytes

    html_text = html_text.replace(
        "<title>Streamlit</title>",
        "<title>STEM Tutor — AI Learning Studio</title>",
        1,
    )
    html_text = html_text.replace(
        '<link rel="shortcut icon" href="./favicon.png" />',
        '<link rel="shortcut icon" type="image/png" href="/favicon.png?v=2" />',
        1,
    )

    if "</head>" in html_text:
        html_text = html_text.replace("</head>", f"{_PWA_HEAD_INJECT}\n  </head>", 1)
    else:
        html_text = f"{_PWA_HEAD_INJECT}\n{html_text}"

    return html_text.encode("utf-8")


class PWAHtmlMiddleware:
    """Pure ASGI middleware that enriches the root HTML shell with PWA metadata."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope.get("method") != "GET"
            or scope.get("path") not in ("/", "")
        ):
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


async def serve_pwa_icon(request: Request) -> Response:
    filename = request.path_params.get("filename", "")
    target = (ICON_DIR / filename).resolve()
    if not target.is_file() or not target.is_relative_to(ICON_DIR):
        return Response("Not found", status_code=404)
    return FileResponse(
        target,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=0, must-revalidate"},
    )


app = st.App(
    str(BASE_DIR / "app.py"),
    routes=[
        Route("/favicon.png", serve_favicon_png, methods=["GET"]),
        Route("/favicon.ico", serve_favicon_ico, methods=["GET"]),
        Route("/manifest.webmanifest", serve_manifest, methods=["GET"]),
        Route("/manifest.json", serve_manifest, methods=["GET"]),
        Route("/sw.js", serve_service_worker, methods=["GET"]),
        Route("/offline.html", serve_offline, methods=["GET"]),
        Route("/pwa-assets/{filename:path}", serve_pwa_icon, methods=["GET"]),
    ],
    middleware=[Middleware(PWAHtmlMiddleware)],
)

if __name__ == "__main__":
    app.run()
