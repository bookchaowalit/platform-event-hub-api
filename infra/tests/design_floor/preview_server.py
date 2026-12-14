#!/usr/bin/env python3
"""Serve the real admin page with sample hub data, for the design floor check (CI only).

The admin page shows its dashboard only after an operator signs in and `/api/status`
answers. The design floor checker cannot sign in, so this server (standard library only,
loopback only) answers like a signed-in hub:

- `/` serves `infra/event-hub/index.html` with the hub's own CSP, and `/api/status`
  answers with `status.json` (sample rows in the shape of `Hub.snapshot()`) plus the
  sources and rules of the real `infra/event-hub/config.json`.
- `/signed-out` serves the same page, and `/api/status` answers 401 to requests made from
  it, so the sign-in form is checked too.
- `/health` answers 200, for the checker to wait on without loading a page.

The page swallows a failed first `/api/status`, so the check could pass on a page that
does not show what the route is for. To stop that, both pages get one more script (PROBE;
no markup or style of its own) that waits until the route's view is on screen: on `/` the
dashboard, every element of it including each table cell, with as many controls and table
rows as the data calls for, one row being an event id only in status.json, and not the
sign-in form; on `/signed-out` every element of the sign-in form, and not the
dashboard, once the 401 `/api/status` has answered and the page has had time to act on
it. "On screen" means not hidden, transparent or invisible, with a
size left after any scroll container clips it, and on top at its centre whatever its
pointer-events (so clip-path or a covering element fails too). It scrolls only what a user
can scroll (overflow auto or scroll, and the page), by setting scroll positions rather
than with scrollIntoView (which moves the browser's Tab starting point), and puts them
back. Then it asks `/preview/shown`.

The checker measures once the page's load event has fired, so PROBE holds that event with
a hidden image, `/preview/wait`, that answers only once the view was reported. If it never
is, the image does not answer in time, the page never finishes loading and the checker
stops with a navigation timeout. As a second guard, a page load that did not report its
view makes every later request answer 500.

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
PAGES = ("/", SIGNED_OUT)
SHOWN = "/preview/shown"
WAIT = "/preview/wait"
# Longer than the checker's page load timeout (Playwright's 30 s), so a view that never
# shows fails the load itself.
WAIT_SECONDS = 60
# A transparent 1x1 GIF for WAIT.
PIXEL = bytes.fromhex(
    "47494638396101000100800000000000ffffff21f90401000000002c00000000010001000002024401003b"
)
# Same as event_hub_transport.ADMIN_CSP (a test keeps the two equal).
ADMIN_CSP = (
    "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"
)
PROBE = b"""<script>(()=>{
const id=x=>document.getElementById(x),q=s=>document.querySelector(s),saved=new Map();
const whole=x=>x?[x,...x.querySelectorAll('*')]:[null];
const keep=a=>{if(!saved.has(a))saved.set(a,[a.scrollLeft,a.scrollTop]);};
const seen=e=>{if(!e||!e.checkVisibility({opacityProperty:true,visibilityProperty:true}))return false;
const mid=x=>{const r=x.getBoundingClientRect();return[(r.left+r.right)/2,(r.top+r.bottom)/2];};
for(let a=e.parentElement;a&&a!==document.documentElement;a=a.parentElement){const c=getComputedStyle(a);
const sx=/auto|scroll/.test(c.overflowX),sy=/auto|scroll/.test(c.overflowY);
if(sx||sy){keep(a);const[ex,ey]=mid(e),[ax,ay]=mid(a);if(sx)a.scrollLeft+=ex-ax;if(sy)a.scrollTop+=ey-ay;}}
keep(document.documentElement);{const[ex,ey]=mid(e);scrollBy(ex-innerWidth/2,ey-innerHeight/2);}
const r=e.getBoundingClientRect();let left=r.left,top=r.top,right=r.right,bottom=r.bottom;
for(let a=e.parentElement;a&&a!==document.documentElement;a=a.parentElement){const c=getComputedStyle(a);
if(c.overflowX!=='visible'||c.overflowY!=='visible'){const b=a.getBoundingClientRect();
left=Math.max(left,b.left);top=Math.max(top,b.top);right=Math.min(right,b.right);bottom=Math.min(bottom,b.bottom);}}
left=Math.max(left,0);top=Math.max(top,0);right=Math.min(right,innerWidth);bottom=Math.min(bottom,innerHeight);
if(right-left<1||bottom-top<1)return false;
const hit=document.elementFromPoint((left+right)/2,(top+bottom)/2);
return !!hit&&(hit===e||e.contains(hit));};
const dashboard=()=>{const row=[...document.querySelectorAll('#events td')].find(td=>td.textContent==='sensor-demo-0005');
const controls=[...document.querySelectorAll('#app input,#app button')];
// The page's own state (a top-level let) says how many of each it should draw: a checkbox
// per source, a checkbox and two number fields per rule, three buttons, a row per item.
if(typeof state==='undefined'||!state)return false;
const rows=t=>document.querySelectorAll('#'+t+' tbody tr').length;
if(controls.length!==Object.keys(state.sources).length+3*state.rules.length+3
||rows('notices')!==state.notifications.length||rows('events')!==state.events.length
||rows('rejections')!==state.rejections.length)return false;
// Every element of the dashboard, each table cell included, must be on screen.
return !seen(id('login'))&&[...whole(id('app')),id('health'),id('refresh'),id('retry'),id('save'),
row].every(seen);};
const signIn=()=>!seen(id('app'))&&[...whole(id('login')),id('loginForm'),id('token'),
q('#loginForm button')].every(seen);
// Signed out, the sign-in form is in the HTML from the start: wait until the page's first
// /api/status has answered (401) and a moment more for the page to act on it, so a page
// that would show the dashboard anyway is caught.
let settled=0;
const answered=()=>{if(!settled&&performance.getEntriesByName(location.origin+'/api/status').some(e=>e.responseEnd>0))settled=performance.now();
return settled>0&&performance.now()-settled>=300;};
const ready=location.pathname==='/signed-out'?()=>answered()&&signIn():dashboard;
const img=new Image();img.alt='';img.hidden=true;img.onload=img.onerror=()=>img.remove();
img.src='/preview/wait';document.body.append(img);
(function look(){const all=document.createElement('style');
all.textContent='*,*::before,*::after{pointer-events:auto!important}';document.head.append(all);
const ok=ready();all.remove();saved.forEach(([x,y],a)=>{a.scrollLeft=x;a.scrollTop=y;});saved.clear();
if(ok){fetch('/preview/shown');return}setTimeout(look,100)})();
})()</script>"""


def sample_status() -> dict[str, Any]:
    state: dict[str, Any] = json.loads((HERE / "status.json").read_text("utf-8"))
    config = json.loads((EVENT_HUB / "config.json").read_text("utf-8"))
    state["sources"] = config["sources"]
    state["rules"] = config["rules"]
    return state


def probed_page() -> bytes:
    page = (EVENT_HUB / "index.html").read_bytes()
    if page.count(b"</html>") != 1:
        raise SystemExit("index.html must end with one </html>")
    return page.replace(b"</html>", PROBE + b"</html>")


class Views:
    """Whether every page load went on to show the view of its route (PROBE asked SHOWN)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.current = ""  # the page loaded last, until it reports its view
        self.broken = False
        self.on_screen = threading.Event()  # the page loaded last reported its view

    def page_load(self, path: str) -> None:
        with self.lock:
            if self.current:
                self.broken = True
            self.current = path
            self.on_screen.clear()

    def shown(self, path: str) -> bool:
        with self.lock:
            if path != self.current:
                return False
            self.current = ""
            self.on_screen.set()
            return True


class Handler(BaseHTTPRequestHandler):
    views = Views()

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
        if path in PAGES:
            self.views.page_load(path)
        if self.views.broken:
            message = "preview: a page load did not show the view of its route"
            return self.send(500, message.encode(), "text/plain; charset=utf-8")
        if path == "/health":
            return self.json(200, {"status": "healthy"})
        if path in PAGES:
            return self.send(200, probed_page(), "text/html; charset=utf-8", csp=True)
        if path == FONT_PATH:
            font = (EVENT_HUB / "fonts/NotoSansThai-Variable.woff2").read_bytes()
            return self.send(200, font, "font/woff2")
        if path == "/api/status":
            if referer == SIGNED_OUT:
                return self.json(401, {"code": "unauthorized"})
            return self.json(200, sample_status())
        if path == WAIT and referer in PAGES:
            if self.views.on_screen.wait(WAIT_SECONDS):
                return self.send(200, PIXEL, "image/gif")
            return self.json(500, {"code": "view_not_shown"})
        if path == SHOWN and referer in PAGES and self.views.shown(referer):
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
