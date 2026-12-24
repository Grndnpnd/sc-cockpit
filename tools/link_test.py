"""Check the Wi-Fi link and the choice between USB and Wi-Fi, with a pretend panel on this PC. Never talks to the game.

    python tools/link_test.py
"""
import asyncio
import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import bridge  # noqa: E402
import panel_link as pl  # noqa: E402
import serial_panel as sp  # noqa: E402
from cryptography.exceptions import InvalidTag  # noqa: E402
from cryptography.hazmat.primitives.ciphers.aead import AESGCM  # noqa: E402

failed = 0
KEY = os.urandom(32)


def check(name, ok, detail=""):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + (f"   {detail}" if detail else ""), flush=True)


class FakePanel:
    """The panel's side of the link, written from the description in link.h."""

    def __init__(self, key):
        self.key, self.lines, self.sock, self.conns = key, [], None, 0
        self.door = socket.create_server(("127.0.0.1", 0))
        self.port = self.door.getsockname()[1]
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.udp.bind(("127.0.0.1", self.port))
        self.open = True
        for job in (self.accept, self.answer):
            threading.Thread(target=job, daemon=True).start()

    def answer(self):
        ident = pl.key_id(self.key).encode()
        while True:
            data, who = self.udp.recvfrom(64)
            if self.open and data == b"SCCP?" + ident:
                self.udp.sendto(b"SCCP!" + ident, who)

    def accept(self):
        while True:
            conn, _ = self.door.accept()
            if not self.open:
                conn.close()
                continue
            threading.Thread(target=self.talk, args=(conn,), daemon=True).start()

    @staticmethod
    def take(conn, n):
        data = b""
        while len(data) < n:
            more = conn.recv(n - len(data))
            if not more:
                raise ConnectionError
            data += more
        return data

    def talk(self, conn):
        try:
            hello = self.take(conn, 20)
            assert hello[:4] == b"SCC1"
            ours = os.urandom(16)
            conn.sendall(b"SCP1" + ours)
            into, out = (AESGCM(pl.derive(self.key, d, hello[4:], ours)) for d in (b"bridge>panel", b"panel>bridge"))
            got, buf, self.out, self.sent = 0, b"", out, 0
            while True:
                size = int.from_bytes(self.take(conn, 2), "big")
                assert 16 < size <= 2048 + 16
                buf += into.decrypt(pl.nonce(got), self.take(conn, size), None)
                got += 1
                if got == 1:
                    self.sock, self.conns = conn, self.conns + 1
                *lines, buf = buf.split(b"\n")
                for line in filter(None, lines):
                    m = json.loads(line)
                    self.lines.append(m)
                    if m["t"] == "hi":
                        self.say({"t": "hello", "dev": "sc-panel", "fw": "0.5.0", "touch": 93, "kid": pl.key_id(self.key), "ip": ""})
                    if m["t"] == "i1":
                        self.say({"t": "ship", "ok": True, "miss": []})
        except (OSError, InvalidTag, AssertionError):
            conn.close()

    def say(self, m):
        text = b">" + json.dumps(m, separators=(",", ":")).encode() + b"\n"
        for i in range(0, len(text), 2048):
            body = self.out.encrypt(pl.nonce(self.sent), text[i:i + 2048], None)
            self.sent += 1
            self.sock.sendall(len(body).to_bytes(2, "big") + body)

    def drop(self):
        if self.sock:
            self.sock.shutdown(socket.SHUT_RDWR)


class FakeUsb:
    """Stands in for the cable: the same lines without encryption."""
    kind = "USB"
    alive, silent, paired = False, False, None
    lines: list = []

    def __init__(self, name):
        if not FakeUsb.alive:
            raise OSError("not there")
        self.name, self.answers = name, b""

    def read(self):
        time.sleep(0.005)
        if not FakeUsb.alive:
            raise OSError("unplugged")
        data, self.answers = self.answers, b""
        return data

    def write(self, data):
        if not FakeUsb.alive:
            raise OSError("unplugged")
        for line in data.split(b"\n"):
            if not line.startswith(b"{"):
                continue
            m = json.loads(line)
            FakeUsb.lines.append(m)
            if m["t"] == "pair":
                FakeUsb.paired = m["k"]
            if m["t"] in ("hi", "pair") and not FakeUsb.silent:
                kid = pl.key_id(bytes.fromhex(FakeUsb.paired)) if FakeUsb.paired else ""
                self.answers += b'>{"t":"hello","dev":"sc-panel","fw":"0.5.0","touch":93,"kid":"%s","ip":""}\n' % kid.encode()

    def close(self):
        pass


async def until(what, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if what():
            return True
        await asyncio.sleep(0.05)
    return False


async def main():
    fake = FakePanel(KEY)
    # -- the encryption
    link = pl.WifiLink("127.0.0.1", KEY, fake.port)
    big = json.dumps({"t": "x", "d": "y" * 14000}).encode() + b"\n"
    link.write(big + b'{"t":"hi"}\n')
    text, end = b"", time.time() + 3
    while b"\n" not in text and time.time() < end:
        text += link.read()
    check("a long message and the answer come through", b'"fw":"0.5.0"' in text and len(fake.lines[0]["d"]) == 14000)
    link.close()
    before = fake.conns
    wrong = pl.WifiLink("127.0.0.1", os.urandom(32), fake.port)
    wrong.write(b'{"t":"hi"}\n')
    try:
        hung_up = wrong.read() == b"" and False
    except OSError:
        hung_up = True
    check("the wrong key gets nothing", hung_up and fake.conns == before)
    pl.own_addresses = lambda: ["127.0.0.1"]
    check("asking around finds the panel", pl.ask_around(KEY, 1, fake.port, "127.0.0.1") == "127.0.0.1")
    check("a panel with another key stays silent", pl.ask_around(os.urandom(32), 0.5, fake.port, "127.0.0.1") is None)

    # -- the choice
    real = pl.WifiLink
    pl.find_wifi = lambda key: real("127.0.0.1", KEY, fake.port) if fake.open else None
    pl.shared_key = lambda: KEY
    pl.remember_address = lambda address: None
    sp.UsbLink, sp.find_port = FakeUsb, lambda: "COM99" if FakeUsb.alive else None
    hub = bridge.Hub(True)
    panel = sp.SerialPanel(hub, "auto", 10)
    jobs = [asyncio.create_task(bridge.mock_loop(hub)), asyncio.create_task(panel.run())]

    def on(kind):
        return lambda: panel.link is not None and panel.link.kind == kind and panel.ready

    def states(lines):
        return sum(m["t"] == "s" for m in lines)

    fake.lines.clear()
    check("without a cable it uses Wi-Fi", await until(on("Wi-Fi"), 4))
    await asyncio.sleep(1.5)
    check("live values arrive over Wi-Fi", states(fake.lines) > 8, f"{states(fake.lines)} in 1.5 s")
    spoken = [m for m in fake.lines if m["t"] == "v"]
    check("the phrases arrive", sum(len(m["l"]) for m in spoken) == sum(len(c["say"]) for c in panel.buttons["voice"]))
    check("phrases are only capitals and spaces", all(re.fullmatch("[A-Z ]+", say) for m in spoken for _, say in m["l"]))

    done = []
    trigger = hub.trigger

    async def spy(name, hold):
        done.append(name)
        return await trigger(name, hold)
    hub.trigger = spy
    gear = next(i for i, c in enumerate(panel.voice) if "gear down" in c["say"])
    fake.say({"t": "said", "id": gear, "p": 0.8})
    fake.say({"t": "press", "id": 1, "a": "v_lights", "h": 0})
    fake.say({"t": "said", "id": -1, "p": 0})
    fake.say({"t": "said", "id": 999, "p": 1})
    await asyncio.sleep(0.5)
    check("a spoken command and a press both reach the game", done == ["v_deploy_landing_system", "v_lights"], str(done))
    acts = [{"action_name": n} for n in ("v_eject", "v_self_destruct", "v_jettison_volatile_cargo", "v_emergency_exit", "v_lights")]
    tricky = {"voice": [{"say": ["x"], "action": a["action_name"]} for a in acts]}
    check("voice can never eject, self destruct, jettison or leave", [c["action"] for c in sp.voice_commands(tricky, acts)] == ["v_lights"])

    def drive(mode="NAVIGATION", spooled=True, state="IDLE"):
        return sp.not_now("v_toggle_qdrive_engagement", {"vehicle": {"state": {
            "master_mode": {"mode": f"VEHICLE_MASTER_MODE_{mode}", "spooled": spooled},
            "quantum_travel": {"state": f"QUANTUM_TRAVEL_STATE_{state}"}}}})
    check("voice starts a jump in NAV, spooled and idle", drive() == "")
    check("voice can never stop a jump", all(drive(state=s) for s in ("ALIGNING", "TRAVELING", "COOLDOWN")))
    check("voice waits for NAV, the spool and a ship", all((drive(mode="SCM"), drive(spooled=False),
                                                          sp.not_now("v_toggle_qdrive_engagement", {"vehicle": None}))))
    check("other commands are not held back", sp.not_now("v_lights_on", {}) == "")

    FakeUsb.alive, FakeUsb.silent = True, True
    await asyncio.sleep(8)
    check("something silent on USB does not take over", on("Wi-Fi")())
    n = states(fake.lines)
    await asyncio.sleep(1)
    check("and Wi-Fi went on meanwhile", states(fake.lines) - n > 5)
    FakeUsb.silent = False
    panel.deaf.clear()
    start = time.time()
    check("plugging the cable in switches to USB", await until(on("USB"), 6), f"{time.time() - start:.1f} s")
    await until(lambda: states(FakeUsb.lines) > 5, 3)
    check("the panel gets the key over the cable, once",
          FakeUsb.paired == KEY.hex() and sum(m["t"] == "pair" for m in FakeUsb.lines) == 1)
    n = states(fake.lines)
    await asyncio.sleep(1)
    check("nothing goes over Wi-Fi while the cable is in", states(fake.lines) == n)
    FakeUsb.alive = False
    start = time.time()
    check("pulling the cable carries on over Wi-Fi", await until(on("Wi-Fi"), 6), f"{time.time() - start:.1f} s")
    n, start = fake.conns, time.time()
    fake.drop()
    check("a lost connection comes back", await until(lambda: fake.conns > n and on("Wi-Fi")(), 6), f"{time.time() - start:.1f} s")
    fake.open = False
    fake.drop()
    await asyncio.sleep(1)
    FakeUsb.alive = True
    check("with Wi-Fi gone the cable still works", await until(on("USB"), 8))
    for j in jobs:
        j.cancel()
    await asyncio.gather(*jobs, return_exceptions=True)
    print("ALL PASS" if not failed else f"{failed} FAILED")


if __name__ == "__main__":
    asyncio.run(main())
    os._exit(bool(failed))
