#!/usr/bin/env python3
"""Serve the real admin page with sample hub data, for the design floor check (CI only).

The admin page shows its dashboard only after an operator signs in and `/api/status`
answers. The design floor checker cannot sign in, so this server (standard library only,
loopback only) answers like a signed-in hub:

- `/` serves `infra/event-hub/index.html` with the hub's own CSP, and `/api/status`
  answers with `status.json` (sample rows in the shape of `Hub.snapshot()`) plus the
  sources and rules of the real `infra/event-hub/config.json`.
- `/signed-out` serves the page unchanged, and `/api/status` answers 401 to requests made
  from it, so the sign-in form is checked too.
- `/health` answers 200, for the checker to wait on without loading a page.

The page swallows a failed first `/api/status` and then shows the sign-in form, so the
check could pass on `/` without seeing the dashboard. To stop that, `/` gets one more
script (PROBE; no markup or style of its own) that waits until the dashboard is shown with the sample
rows and the sign-in form is hidden, then asks `/preview/shown`. Every load of `/` must do
that before the next page load; otherwise every later request answers 500 and the check
fails. The checker measures once the page's load event has fired, so PROBE also holds that
event: it adds a hidden image, `/preview/wait`, that answers only once the dashboard was
reported (or after WAIT_SECONDS), so the dashboard is on screen before anything is
measured. Keep `/signed-out` after `/` in design-floor.json, so the last `/` load is
followed by one.

Nothing here is used by the hub itself, and the hub's image does not contain it.
"""

from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
EVENT_HUB = HERE.parents[1] / "event-hub"
FONT_PATH = "/fonts/NotoSansThai-Variable.woff2"
SIGNED_OUT = "/signed-out"
SHOWN = "/preview/shown"
WAIT = "/preview/wait"
WAIT_SECONDS = 15
# A transparent 1x1 GIF for WAIT.
PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b"
)
# Same as event_hub_transport.ADMIN_CSP (a test keeps the two equal).
ADMIN_CSP = (
    "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)
# Holds the load event with a hidden image (WAIT) and reports that the dashboard is drawn:
# #app, a source and a rule control, and a row of each table rendered visible (not
# display:none, visibility:hidden or opacity 0), one of them an event id that is only in
# status.json, and #login not visible.
PROBE = (
    b"<script>(()=>{const end=Date.now()+15000,id=x=>document.getElementById(x),"
    b"q=s=>document.querySelector(s),"
    b"v=e=>!!e&&e.checkVisibility({opacityProperty:true,visibilityProperty:true}),"
    b"img=new Image();img.alt='';img.hidden=true;img.onload=img.onerror=()=>img.remove();"
    b"img.src='" + WAIT.encode() + b"';document.body.append(img);"
    b"(function look(){const row=[...document.querySelectorAll('#events td')]"
    b".find(td=>td.textContent==='sensor-demo-0005');"
    b"if(!v(id('login'))&&[id('app'),q('#sources input'),q('#rules input[type=number]'),"
    b"row,q('#notices td'),q('#rejections td')].every(v))"
    b"{fetch('" + SHOWN.encode() + b"');return}"
    b"if(Date.now()<end)setTimeout(look,100)})()})()</script>"
)


def sample_status() -> dict[str, Any]:
    state: dict[str, Any] = json.loads((HERE / "status.json").read_text("utf-8"))
    config = json.loads((EVENT_HUB / "config.json").read_text("utf-8"))
    state["sources"] = config["sources"]
    state["rules"] = config["rules"]
    return state


def dashboard_page() -> bytes:
    page = (EVENT_HUB / "index.html").read_bytes()
    if page.count(b"</html>") != 1:
        raise SystemExit("index.html must end with one </html>")
    return page.replace(b"</html>", PROBE + b"</html>")


class Dashboard:
    """Whether every load of `/` went on to show the dashboard (PROBE asked SHOWN)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.waiting = False  # `/` was served and has not reported the dashboard yet
        self.broken = False
        self.on_screen = (
            threading.Event()
        )  # the last load of `/` reported the dashboard

    def page_load(self, path: str) -> None:
        with self.lock:
            if self.waiting:
                self.broken = True
            self.waiting = path == "/"
            self.on_screen.clear()

    def shown(self) -> None:
        with self.lock:
            self.waiting = False
            self.on_screen.set()


class Handler(BaseHTTPRequestHandler):
    dashboard = Dashboard()

    def log_message(self, *_args: Any) -> None:
        pass

    def send(
        self, code: int, body: bytes, content_type: str, csp: bool = False
    ) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if csp:
            self.send_header("Content-Security-Policy", ADMIN_CSP)
        self.end_headers()
        self.wfile.write(body)

    def json(self, code: int, value: dict[str, Any]) -> None:
        self.send(code, json.dumps(value).encode(), "application/json")

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        referer = urlsplit(self.headers.get("Referer", "")).path
        if path in ("/", SIGNED_OUT):
            self.dashboard.page_load(path)
        if self.dashboard.broken:
            message = "preview: a load of / did not show the dashboard"
            return self.send(500, message.encode(), "text/plain; charset=utf-8")
        if path == "/health":
            return self.json(200, {"status": "healthy"})
        if path == "/":
            return self.send(
                200, dashboard_page(), "text/html; charset=utf-8", csp=True
            )
        if path == SIGNED_OUT:
            page = (EVENT_HUB / "index.html").read_bytes()
            return self.send(200, page, "text/html; charset=utf-8", csp=True)
        if path == FONT_PATH:
            font = (EVENT_HUB / "fonts/NotoSansThai-Variable.woff2").read_bytes()
            return self.send(200, font, "font/woff2")
        if path == "/api/status":
            if referer == SIGNED_OUT:
                return self.json(401, {"code": "unauthorized"})
            return self.json(200, sample_status())
        if path == WAIT and referer == "/":
            self.dashboard.on_screen.wait(WAIT_SECONDS)
            return self.send(200, PIXEL, "image/gif")
        if path == SHOWN and referer == "/":
            self.dashboard.shown()
            return self.json(200, {"status": "shown"})
        return self.json(404, {"code": "not_found"})

    def do_POST(self) -> None:
        # Sign-in, retry and saving are not part of the preview.
        self.json(403, {"code": "preview_only"})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=4179)
    args = parser.parse_args()
    ThreadingHTTPServer(("127.0.0.1", args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
