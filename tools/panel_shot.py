"""Test tool for the USB panel: fetch what it is drawing, or tap it. Stop the bridge first (it holds the port).

    python tools/panel_shot.py out.png                   # screenshot
    python tools/panel_shot.py out.png --mock 6          # run fake game data for 6 s first
    python tools/panel_shot.py out.png --mock 4 --tap 966,24 --tap 80,120
    python tools/panel_shot.py out.png --mock 4 --mode missile   # combat, missile, scanning, mining or salvage
"""
import argparse
import asyncio
import struct
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import bridge  # noqa: E402
import serial_panel as sp  # noqa: E402


def png(path, w, h, rgb):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    rows = b"".join(b"\0" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


def grab(port, path):
    port.reset_input_buffer()
    port.write(b'\n{"t":"shot"}\n')  # the first newline ends any half-sent line
    deadline = time.time() + 15
    while time.time() < deadline:
        line = port.readline()
        if line.startswith(b">SHOT"):
            break
    else:
        sys.exit("no screenshot from the panel")
    _, w, h, size = line.split()
    w, h, size = int(w), int(h), int(size)
    data = b""
    while len(data) < size and time.time() < deadline:
        data += port.read(min(4096, size - len(data)))
    out = bytearray()
    for i in range(0, len(data) - 3, 4):
        run, c = struct.unpack_from("<HH", data, i)
        r, g, b = c >> 11, (c >> 5) & 63, c & 31
        out += bytes(((r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31)) * run
    ok = len(out) == w * h * 3
    out = out[:w * h * 3].ljust(w * h * 3, b"\0")
    png(path, w, h, bytes(out))
    print(f"{path}: {w}x{h}, {size} bytes sent, {'complete' if ok else 'INCOMPLETE'}")


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--port", default=None)
    ap.add_argument("--mock", type=float, default=0)
    ap.add_argument("--tap", action="append", default=[], help="x,y to tap, or x,y,x2,y2,ms to drag")
    ap.add_argument("--page", type=int, help="0 flight, 1 ship, 2 pilot, 3 all, 4 combat or turret, 5 mining, salvage or scan")
    ap.add_argument("--ship", help="fly this one in the demo, by the game's name for it: DRAK_Vulture")
    ap.add_argument("--mode", help="put the made-up ship in this mode; its tab opens by itself")
    ap.add_argument("--perf", type=float, default=0, help="measure drawing speed for this many seconds")
    ap.add_argument("--wait", type=float, default=0.6, help="seconds after each tap")
    args = ap.parse_args()
    if args.ship:
        bridge.MOCK_SHIPS[:] = [(args.ship.split("_", 1)[-1].replace("_", " "), args.ship, "")]
    if args.mock:
        hub = bridge.Hub(True)
        panel = sp.SerialPanel(hub, args.port or "auto", 10)
        if args.page is not None or args.mode:
            panel.tabs.was_hit = lambda *_: False  # the made-up attack would open Combat over the page you asked for
        jobs = [asyncio.create_task(bridge.mock_loop(hub)), asyncio.create_task(panel.run())]
        await asyncio.sleep(1.5)
        if args.mode:
            hub.mock_toggles["mode"] = getattr(bridge.pb, f"ACTOR_OPERATOR_MODE_{args.mode.upper()}")
        if args.page is not None:
            await asyncio.to_thread(panel.write, {"t": "page", "n": args.page})
        await asyncio.sleep(args.mock)
        if args.perf:
            await asyncio.to_thread(panel.write, {"t": "perf"})
            await asyncio.sleep(args.perf)
            await asyncio.to_thread(panel.write, {"t": "perf"})
            await asyncio.sleep(0.3)
        for tap in args.tap:
            touch = dict(zip(("x", "y", "x2", "y2", "ms"), map(int, tap.split(","))))
            await asyncio.to_thread(panel.write, {"t": "tap", **touch})
            await asyncio.sleep(args.wait)
        for j in jobs:
            j.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        await asyncio.sleep(0.3)
    port = sp.open_port(args.port or sp.find_port())
    port.timeout = 1
    grab(port, args.out)
    port.close()


asyncio.run(main())
