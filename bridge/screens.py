"""Tablets, phones and touch monitors: the panel's pages in a browser. You add each one on the page /screens on this PC.

A screen on this PC needs nothing else. Any other one gets its own key, inside the link and its QR code. The network port is
only open while at least one such screen is on the list, and it serves nothing but those pages. The list, with the keys, is
in bridge/screens.json."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import ipaddress
import json
import os
import queue
import secrets
import socket
import time
from pathlib import Path
from urllib.parse import urlsplit

from aiohttp import WSMsgType, web

import panel_link
from focus import Sheet
from serial_panel import SerialPanel

ROOT = Path(__file__).resolve().parent.parent
WEB, FILE = ROOT / "web", ROOT / "bridge" / "screens.json"
KINDS = {"tablet": "Tablet", "phone": "Phone", "monitor": "Touch monitor", "other": "Other screen"}
FILES = {name: (WEB / name, kind) for name, kind in {
    "index.html": "text/html", "screen.css": "text/css", "panel.js": "text/javascript", "hmac.js": "text/javascript",
    "panel.wasm": "application/wasm", "awake.mp4": "video/mp4", "icon.png": "image/png"}.items()}
FILES["sounds.bin"] = (ROOT / "panel" / "src" / "assets" / "sounds.bin", "application/octet-stream")
for _font in ("oxanium-latin-500-normal.woff", "oxanium-latin-600-normal.woff", "materialdesignicons-webfont.ttf"):
    FILES["fonts/" + _font] = (ROOT / "panel" / "fonts" / _font, "font/" + _font.rsplit(".", 1)[1])
LOCAL = {"127.0.0.1", "::1", "localhost"}
BEHIND = 100  # messages waiting: the screen has not kept up for some seconds, so start again


# ---------- who may talk to the bridge ----------
def own_host(host: str) -> bool:
    """An address or this PC's own name. Any other name is a website that points its name at this PC."""
    name = (urlsplit("//" + host).hostname or "").lower()
    if name in LOCAL or name in (own := socket.gethostname().lower(), own + ".local"):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


@web.middleware
async def guard(request: web.Request, handler):
    """Any website you have open could otherwise press your ship's buttons: browsers let pages call this PC."""
    origin = request.headers.get("Origin")
    if not own_host(request.host) or (origin is not None and urlsplit(origin).netloc.lower() != request.host.lower()):
        return web.Response(status=403, text="Not from here")
    return await handler(request)


async def sign(_request, response) -> None:
    response.headers["X-Frame-Options"] = "DENY"  # nor may a website show these pages inside its own
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers.setdefault("Cache-Control", "no-cache")


def is_local(request: web.Request) -> bool:
    return (request.remote or "") in LOCAL


def proof(key: str, text: str) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


# ---------- one screen ----------
class ScreenLink:
    """The same lines of text as over the USB cable, over a WebSocket."""
    kind = "Screen"

    def __init__(self, name: str, loop: asyncio.AbstractEventLoop):
        self.name, self.loop, self.closed = name, loop, False
        self.into: queue.Queue = queue.Queue()
        self.out: asyncio.Queue = asyncio.Queue()

    def read(self) -> bytes:
        if self.closed:
            raise OSError("closed")
        try:
            return self.into.get(timeout=0.2)
        except queue.Empty:
            return b""

    def write(self, data: bytes) -> None:
        if self.closed or self.out.qsize() > BEHIND:
            self.closed = True
            raise OSError("closed")
        self.loop.call_soon_threadsafe(self.out.put_nowait, data.decode())

    def close(self) -> None:
        self.closed = True
        self.into.put(b"")


class ScreenPanel(SerialPanel):
    pause = 0  # a browser takes a picture in one go

    async def watch(self) -> None:
        await asyncio.Event().wait()  # the browser connects by itself: there is no other link to look for


# ---------- all of them ----------
class Screens:
    def __init__(self, hub, rate: float, memory, port: int, file: Path | None = None):
        self.hub, self.rate, self.memory, self.port, self.file = hub, rate, memory, port, file or FILE
        self.on: dict[web.WebSocketResponse, str] = {}  # who is connected now
        self.lan: web.AppRunner | None = None
        self.problem = ""
        self.lock = asyncio.Lock()
        try:
            read = json.loads(self.file.read_text(encoding="utf-8"))
            self.list = [s for s in read if all(isinstance(s.get(k), str) for k in ("id", "key", "name", "kind"))]
        except (OSError, ValueError, AttributeError, TypeError):
            self.list = []

    def save(self) -> None:
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(self.list, indent=1), encoding="utf-8")
        os.replace(new, self.file)

    def find(self, ident) -> dict | None:
        return next((s for s in self.list if s["id"] == ident), None)

    # -- the port on your network ------------------------------------------------------------------------
    async def listen(self) -> None:
        """Open while a tablet, phone or other computer is on the list, else closed."""
        async with self.lock:
            wanted = any(s["kind"] != "monitor" for s in self.list)
            if wanted and not self.lan:
                app = web.Application(middlewares=[guard])
                app.on_response_prepare.append(sign)
                self.pages(app, "/")
                self.lan = web.AppRunner(app, access_log=None)
                await self.lan.setup()
                try:
                    await web.TCPSite(self.lan, "0.0.0.0", self.port).start()
                    self.problem = ""
                    print(f"[screens] tablets and phones: port {self.port} is open on your network", flush=True)
                except OSError as err:
                    await self.lan.cleanup()
                    self.lan, self.problem = None, f"Port {self.port} is in use by another program"
                    print(f"[screens] {self.problem}: {err}", flush=True)
            elif not wanted and self.lan:
                await self.lan.cleanup()
                self.lan = None
                print("[screens] no tablets or phones left: the port is closed", flush=True)

    # -- pages -------------------------------------------------------------------------------------------
    def pages(self, app: web.Application, at: str) -> None:
        async def file(request):
            path, kind = FILES.get(request.match_info.get("name") or "index.html", (None, ""))
            if not path:
                raise web.HTTPNotFound()
            return web.FileResponse(path, headers={"Cache-Control": "no-cache", "Content-Type": kind + ("; charset=utf-8" if kind.startswith("text") else "")})  # after an update no screen keeps the old one
        app.router.add_get("/screen/ws", self.connect)
        app.router.add_get(at, file)
        app.router.add_get(at + "{name:.+}", file)

    async def connect(self, request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=10, timeout=1, max_msg_size=4096)  # a tablet that sleeps does not say goodbye
        await ws.prepare(request)
        nonce = secrets.token_hex(16)
        await ws.send_json({"t": "who", "n": nonce})
        try:
            me = await ws.receive_json(timeout=5)
            ident, theirs = str(me.get("id") or ""), str(me.get("n") or "")
        except (asyncio.TimeoutError, TypeError, ValueError, AttributeError):
            await ws.close()
            return ws
        screen = self.find(ident)
        if screen and 16 <= len(theirs) <= 64 and hmac.compare_digest(proof(screen["key"], "screen" + nonce + theirs).encode(), str(me.get("proof") or "").encode()):
            await ws.send_json({"t": "yes", "proof": proof(screen["key"], "bridge" + theirs + nonce)})
        elif not ident and is_local(request):
            await ws.send_json({"t": "yes"})
        else:
            await ws.send_json({"t": "no", "m": "This screen is not on the list.\nAdd it on your PC: http://127.0.0.1:8765/screens"})
            await ws.close()
            return ws
        own = str(me.get("own") or "")
        await self.serve(ws, screen["name"] if screen else "this PC", ident, own if is_local(request) and own.startswith("SC Cockpit panel ") else "")
        return ws

    async def serve(self, ws: web.WebSocketResponse, name: str, ident: str, own: str) -> None:
        link = ScreenLink(name, asyncio.get_running_loop())
        panel = ScreenPanel(self.hub, "off", self.rate, self.memory)
        panel.link = link
        panel.played = -1e9  # without a game it starts with the idle page, not with empty dials
        sheet = await asyncio.to_thread(Sheet, own, lambda x, y, down: touched(x, y, down)) if own else None

        def touched(x: int, y: int, down: bool) -> None:
            try:
                link.write(json.dumps({"t": "touch", "x": x, "y": y, "d": down}).encode())
            except OSError:
                pass  # the window was just closed

        async def send() -> None:
            while True:
                await ws.send_str(await link.out.get())

        async def listen() -> None:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT and msg.data.startswith('{"t":"sheet"'):
                    if sheet:
                        sheet.show('"on":true' in msg.data)
                elif msg.type == WSMsgType.TEXT and "\n" not in msg.data:
                    link.into.put(b">" + msg.data.encode() + b"\n")
        self.on[ws] = ident
        print(f"[screens] {name}: connected", flush=True)
        jobs = [asyncio.create_task(j) for j in (panel.serve(), send(), listen())]
        try:
            await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
        finally:
            self.on.pop(ws, None)
            link.close()
            if sheet:
                sheet.close()
            for job in jobs[1:]:
                job.cancel()
            await asyncio.gather(*jobs, return_exceptions=True)
            await ws.close()
            print(f"[screens] {name}: disconnected", flush=True)

    # -- the setup page, on this PC only -------------------------------------------------------------------
    def setup(self, app: web.Application, folder: Path) -> None:
        def here(request) -> None:
            if not is_local(request):
                raise web.HTTPForbidden(text="Only on the PC itself")

        async def page(request):
            here(request)
            return web.FileResponse(folder / "screens.html")

        async def listing(request):
            here(request)
            return web.json_response({"screens": [{**s, "on": s["id"] in self.on.values()} for s in self.list], "port": self.port,
                                      "addresses": await asyncio.to_thread(addresses), "problem": self.problem,
                                      "here": "" in self.on.values()})

        async def add(request):
            here(request)
            body = await request.json()
            kind = body.get("kind") if body.get("kind") in KINDS else "other"
            name = " ".join(str(body.get("name") or KINDS[kind]).split())[:40]
            screen = {"id": secrets.token_hex(3), "key": secrets.token_urlsafe(16), "name": name, "kind": kind, "added": int(time.time())}
            self.list.append(screen)
            self.save()
            await self.listen()
            return web.json_response(screen)

        async def remove(request):
            here(request)
            ident = request.match_info["id"]
            self.list = [s for s in self.list if s["id"] != ident]
            self.save()
            for ws, who in list(self.on.items()):
                if who == ident:
                    await ws.send_json({"t": "no", "m": "This screen was removed on the PC."})
                    await ws.close()
            await self.listen()
            return web.json_response({"ok": True})

        app.router.add_get("/screens", page)
        app.router.add_get("/api/screens", listing)
        app.router.add_post("/api/screens", add)
        app.router.add_delete("/api/screens/{id}", remove)


def addresses() -> list[str]:
    """This PC's addresses on your network, the one it reaches the internet with first."""
    found = [a for a in panel_link.own_addresses() if a and not a.startswith("169.254.")]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))  # sends nothing: it only looks up the way
            main = sock.getsockname()[0]
        except OSError:
            return found
    return [main] + [a for a in found if a != main]
